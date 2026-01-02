import logging
import os
import random
import string
import subprocess
import time

import socket
from contextlib import closing


def find_free_port():
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(('', 0))
        return s.getsockname()[1]



class ServerManager(object):
    def __init__(self, opt_dict):
        log_level = logging.INFO
        logging.basicConfig(format='%(levelname)s: %(message)s', level=log_level)

        self._proc = None
        self._outs = None
        self._errs = None

    def reset(self, host="127.0.0.1", port=2000):
        raise NotImplementedError("This function is to be implemented")

    def wait_until_ready(self, wait=10.0):
        time.sleep(wait)


class ServerManagerDocker(ServerManager):

    def __init__(self, opt_dict):
        super(ServerManagerDocker, self).__init__(opt_dict)
        self._docker_name = opt_dict['docker_name']
        self._gpu = opt_dict['gpu']
        self._quality_level = opt_dict['quality_level']
        self._docker_id = ''
        
        # 新增：支持自定义容器名称
        self._custom_container_name = opt_dict.get('custom_container_name', '')
        # 如果没有提供自定义名称，使用随机生成（保持向后兼容）
        if not self._custom_container_name:
            import random
            import string
            self._custom_container_name = ''.join(random.choice(string.ascii_uppercase + string.digits) for _ in range(64))

    def reset(self, host="127.0.0.1", port=2000):
        # 首先检查是否需要清理现有容器
        if self._proc is not None:
            logging.info('Stopping previous server [PID=%s]', self._proc.pid)
            self.stop()
            if self._proc:
                self._proc.kill()
                try:
                    self._outs, self._errs = self._proc.communicate(timeout=5)
                except:
                    pass

        # 停止可能存在的同名自定义容器
        try:
            # 检查并停止所有使用相同端口的容器
            result = subprocess.run(
                ['docker', 'ps', '-a', '--filter', f'name={self._custom_container_name}', '--format', '{{.Names}}'],
                capture_output=True, text=True
            )
            if self._custom_container_name in result.stdout:
                print(f"停止已存在的容器: {self._custom_container_name}")
                subprocess.run(['docker', 'stop', self._custom_container_name], check=False, timeout=30)
                subprocess.run(['docker', 'rm', self._custom_container_name], check=False, timeout=10)
        except Exception as e:
            print(f"清理现有容器时出错: {e}")

        # 设置环境变量
        my_env = os.environ.copy()
        my_env["NV_GPU"] = str(self._gpu)

        # 构建Docker命令 - 使用传入的port参数
        docker_cmd = [
            'docker', 'run', 
            '--name', self._custom_container_name,
            '--rm', '-d', 
            '-p', f'{port}-{port+2}:{port}-{port+2}',
            '--gpus', f'device={self._gpu}', 
            '--cpus', '5.0',
            '-it', self._docker_name, 
            '/bin/bash', './CarlaUE4.sh', '-RenderOffscreen',
            f'-quality-level={self._quality_level}', 
            f'-carla-port={port}'
        ]

        print(f"启动Docker容器，映射端口: {port}-{port+2}, 容器名: {self._custom_container_name}")

        try:
            self._proc = subprocess.Popen(docker_cmd, shell=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=my_env)
            self._docker_id = self._custom_container_name
            self._current_port = port
            
            # 等待容器启动
            self._wait_for_container_ready(port)
            
        except Exception as e:
            self.stop()
            raise RuntimeError(f'Cannot start docker {self._docker_name}: {e}')

    def _wait_for_container_ready(self, port, max_wait_time=180):
        """等待容器完全启动 - Town13需要更长时间"""
        print(f"等待CARLA服务器在端口 {port} 启动（Town13可能需要2-3分钟）...")
        
        start_time = time.time()
        container_up = False
        while time.time() - start_time < max_wait_time:
            elapsed = int(time.time() - start_time)
            
            # 检查容器状态
            try:
                result = subprocess.run(
                    ['docker', 'ps', '--filter', f'name={self._custom_container_name}', '--format', '{{.Status}}'],
                    capture_output=True, text=True, timeout=10
                )
                if 'Up' in result.stdout:
                    container_up = True
                    # 检查端口是否可连接
                    if self._check_port_connectivity(port):
                        print(f"✅ CARLA服务器在端口 {port} 已就绪（耗时 {elapsed}秒）")
                        return True
                    else:
                        print(f"⏳ 容器已启动，等待端口就绪... ({elapsed}s/{max_wait_time}s)")
                else:
                    # 容器可能还在启动或已退出
                    print(f"⏳ 等待容器启动... ({elapsed}s/{max_wait_time}s)")
                    # 检查容器是否异常退出
                    exit_check = subprocess.run(
                        ['docker', 'ps', '-a', '--filter', f'name={self._custom_container_name}', '--format', '{{.Status}}'],
                        capture_output=True, text=True, timeout=10
                    )
                    if 'Exited' in exit_check.stdout:
                        # 获取容器日志
                        logs = subprocess.run(
                            ['docker', 'logs', '--tail', '50', self._custom_container_name],
                            capture_output=True, text=True, timeout=10
                        )
                        raise RuntimeError(f"❌ Docker容器异常退出！\n容器日志:\n{logs.stdout}\n{logs.stderr}")
            except subprocess.TimeoutExpired:
                print(f"⚠️  Docker命令超时 ({elapsed}s)")
            except RuntimeError:
                raise  # 重新抛出RuntimeError
            except Exception as e:
                print(f"⚠️  检查容器状态时出错: {e}")
            
            time.sleep(5)
        
        # 超时后提供详细的错误信息
        if container_up:
            error_msg = f"❌ CARLA容器启动超时：容器已启动但端口 {port} 在 {max_wait_time}秒内未就绪（Town13加载过慢或端口被占用）"
        else:
            error_msg = f"❌ CARLA容器启动超时：容器在 {max_wait_time}秒内未进入运行状态"
        
        # 尝试获取容器日志帮助调试
        try:
            logs = subprocess.run(
                ['docker', 'logs', '--tail', '50', self._custom_container_name],
                capture_output=True, text=True, timeout=10
            )
            error_msg += f"\n\n容器日志（最后50行）:\n{logs.stdout}\n{logs.stderr}"
        except:
            pass
        
        raise RuntimeError(error_msg)

    def _check_port_connectivity(self, port, timeout=3):
        """检查端口连接性（减少超时避免阻塞）"""
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout)
                result = sock.connect_ex(('localhost', port))
                return result == 0
        except:
            return False

    def stop(self):
        """停止Docker容器"""
        # 停止容器（使用实际容器名称）
        if hasattr(self, '_docker_id') and self._docker_id:
            try:
                print(f"停止Docker容器: {self._docker_id}")
                subprocess.run(['docker', 'stop', self._docker_id], check=False, timeout=30)
                subprocess.run(['docker', 'rm', self._docker_id], check=False, timeout=10)
            except Exception as e:
                print(f"停止容器时出错: {e}")
        
        # 同时停止进程
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=5)
            except:
                try:
                    self._proc.kill()
                    self._proc.wait(timeout=5)
                except:
                    pass

    # 新增方法：获取当前容器名称
    def get_container_name(self):
        return getattr(self, '_docker_id', '')