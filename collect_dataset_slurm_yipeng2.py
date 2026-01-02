"""
Generates a dataset for training on a single machine with Docker.
Monitors the data collection and continues crashed processes.
Best run inside a tmux terminal.
"""

from datetime import datetime
import os
import subprocess
import time
import glob
import json
from pathlib import Path
import random
import re
import signal
import psutil
import socket
import threading

# 全局端口锁和端口管理
port_lock = threading.Lock()
used_ports = set()
port_range_start = 2000
port_range_end = 40000

def find_free_port_with_lock(start_port=None, end_port=None):
    """线程安全的端口查找"""
    global used_ports
    
    start_port = start_port or port_range_start
    end_port = end_port or port_range_end
    
    with port_lock:
        # 尝试随机端口，避免冲突
        import random
        ports_to_try = list(range(start_port, end_port + 1))
        random.shuffle(ports_to_try)
        
        for port in ports_to_try:
            if port in used_ports:
                continue
                
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    s.bind(('localhost', port))
                    used_ports.add(port)
                    print(f"分配端口: {port} (已使用端口数: {len(used_ports)})")
                    return port
                except OSError:
                    continue
        
        raise RuntimeError(f"在范围 {start_port}-{end_port} 内找不到空闲端口")

def release_port(port):
    """释放端口"""
    global used_ports
    with port_lock:
        if port in used_ports:
            used_ports.remove(port)
            print(f"释放端口: {port}")

def make_docker_command(data_save_root, code_dir, route_file_number, agent_name, agent_config, route_file, checkpoint_endpoint, save_path, port, carla_root, town, repetition, gpu_id):
    """
    修复命令行参数格式问题
    gpu_id: 指定使用的GPU编号
    """
    jobfile = f"{data_save_root}/start_files/{route_file_number}_Rep{repetition}.sh"
    Path(jobfile).parent.mkdir(parents=True, exist_ok=True)
    
    work_dir = "/data/zyp/carla_garage"
    carla_root = "/data/zyp/carla_garage/carla"
    
    env_vars = {
        'CARLA_ROOT': carla_root,
        'WORK_DIR': work_dir,
        'PYTHONPATH': f"{os.environ.get('PYTHONPATH', '')}:{carla_root}/PythonAPI/carla:{work_dir}/scenario_runner_autopilot:{work_dir}/leaderboard",
        'SCENARIO_RUNNER_ROOT': f"{work_dir}/scenario_runner_autopilot",
        'LEADERBOARD_ROOT': f"{work_dir}/leaderboard",
        'DATAGEN': '1',
        'SAVE_PATH': save_path,
        'TOWN': town,
        'REPETITION': str(repetition),
        'DEBUG_CHALLENGE': '0',
        'REPETITIONS': '1',
        'TEAM_AGENT': agent_name,
        'CHALLENGE_TRACK_CODENAME': 'MAP',
        'ROUTES': route_file,
        'TM_SEED': str(random.randint(1000, 9999)),
        'CHECKPOINT_ENDPOINT': checkpoint_endpoint,
        'TEAM_CONFIG': '/data/zyp/carla_garage/agent_config',
        'RESUME': '1',
        'CARLA_PORT': str(port),
        'GPU_ID': str(gpu_id)  # 添加GPU编号环境变量
    }
    
    env_string = '\n'.join([f'export {k}="{v}"' for k, v in env_vars.items()])
    
    # 修复：使用正确的参数格式，避免行尾的反斜杠问题
    docker_template = f"""#!/bin/bash
set -e

# 设置环境变量
{env_string}

export PYTHONPATH="{carla_root}/PythonAPI/carla/":"{work_dir}/scenario_runner_autopilot":"{work_dir}/leaderboard":$PYTHONPATH

echo "=== 任务启动信息 ==="
echo "路由文件: {route_file}"
echo "保存路径: {save_path}"
echo "城镇: {town}"
echo "端口: {port}"
echo "容器名称: carla_data_gen_{route_file_number}_Rep{repetition}"

# 生成唯一的容器名称
CONTAINER_NAME="carla_data_gen_{route_file_number}_Rep{repetition}"

# 检查是否已有同名容器在运行，如果有则停止
if docker ps --format "{{.Names}}" | grep -q "$CONTAINER_NAME"; then
    echo "停止已存在的容器: $CONTAINER_NAME"
    docker stop "$CONTAINER_NAME" || true
    docker rm "$CONTAINER_NAME" || true
fi

# 运行评估器（在Docker容器中）
cd {work_dir}

# 修复：使用正确的参数格式，避免行尾反斜杠问题
python leaderboard_evaluator_yipeng.py \\
    --routes="{route_file}" \\
    --track=MAP \\
    --checkpoint="{checkpoint_endpoint}" \\
    --agent="{agent_name}" \\
    --agent-config="/data/zyp/carla_garage/agent_config" \\
    --docker="carlayipeng:0.9.15" \\
    --docker-name="$CONTAINER_NAME" \\
    --port={port} \\
    --gpu={gpu_id} \\
    --resume=1

EXIT_CODE=$?
echo "评估完成，退出代码: $EXIT_CODE"

exit $EXIT_CODE
"""

    with open(jobfile, "w", encoding="utf-8") as f:
        f.write(docker_template)
    
    os.chmod(jobfile, 0o755)
    
    return jobfile


def get_running_docker_containers(container_name_pattern):
    """获取正在运行的Docker容器"""
    try:
        result = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}::{{.Image}}::{{.Status}}"],
            capture_output=True, text=True
        )
        
        running_containers = []
        if result.returncode == 0:
            for line in result.stdout.strip().split('\n'):
                if line and container_name_pattern in line:
                    parts = line.split('::')
                    if len(parts) >= 3:
                        running_containers.append({
                            'name': parts[0],
                            'image': parts[1],
                            'status': parts[2]
                        })
        return running_containers
    except Exception as e:
        print(f"获取Docker容器列表错误: {e}")
        return []


def stop_docker_container(container_name):
    """停止Docker容器"""
    try:
        print(f"停止Docker容器: {container_name}")
        # 先尝试正常停止
        subprocess.run(["docker", "stop", container_name], timeout=30)
        # 然后移除容器
        subprocess.run(["docker", "rm", container_name], timeout=10)
        return True
    except subprocess.TimeoutExpired:
        print(f"停止容器 {container_name} 超时，强制停止")
        try:
            subprocess.run(["docker", "kill", container_name])
            subprocess.run(["docker", "rm", "-f", container_name])
            return True
        except Exception as e:
            print(f"强制停止容器 {container_name} 失败: {e}")
            return False
    except Exception as e:
        print(f"停止容器 {container_name} 失败: {e}")
        return False


def find_result_file(routefile_number, repetition, scenario_type, town="Town13"):
    """查找结果文件 - 严格按照指定路径格式"""
    base_path = "/data/zyp/carla_garage/dataset"
    
    # 精确匹配路径：/data/zyp/carla_garage/dataset/Routes_Accident_Repetition0/Town13_Rep0_1700_0_route0_12_25_14_51_35/results.json.gz
    # 构建精确的父目录路径 - routefile_number 是完整的 "1700_0"，后面直接跟 _route
    parent_dir_pattern = f"Routes_{scenario_type}_Repetition{repetition}/{town}_Rep{repetition}_{routefile_number}_route*_*_*_*_*_*"
    parent_dirs = glob.glob(os.path.join(base_path, parent_dir_pattern))
    
    if parent_dirs:
        for parent_dir in parent_dirs:
            result_file = os.path.join(parent_dir, "results.json.gz")
            if os.path.exists(result_file):
                return result_file
    
    return None

def get_all_docker_containers(container_name_pattern):
    """获取所有Docker容器（包括已停止的）"""
    try:
        result = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}}::{{.Image}}::{{.Status}}"],
            capture_output=True, text=True
        )
        
        all_containers = []
        if result.returncode == 0:
            for line in result.stdout.strip().split('\n'):
                if line and container_name_pattern in line:
                    parts = line.split('::')
                    if len(parts) >= 3:
                        all_containers.append({
                            'name': parts[0],
                            'image': parts[1],
                            'status': parts[2]
                        })
        return all_containers
    except Exception as e:
        print(f"获取Docker容器列表错误: {e}")
        return []
        
def check_job_status_by_container(routefile_number, repetition, scenario_type, town="Town13"):
    """通过Docker容器和结果文件检查任务状态"""
    container_name_pattern = f"carla_data_gen_{routefile_number}_Rep{repetition}"
    
    # 1. 首先检查结果文件（最可靠的完成标志）
    result_file_path = find_result_file(routefile_number, repetition, scenario_type, town)
    if result_file_path and os.path.exists(result_file_path):
        try:
            file_size = os.path.getsize(result_file_path)
            if file_size > 0:
                print(f"找到有效结果文件: {result_file_path}")
                return "completed", result_file_path
        except Exception as e:
            print(f"检查结果文件错误: {e}")
    
    # 2. 检查Docker容器状态
    containers = get_running_docker_containers(container_name_pattern)
    if containers:
        print(f"找到运行中容器: {[c['name'] for c in containers]}")
        return "running", None
    
    # 3. 检查所有容器（包括已停止的）
    all_containers = get_all_docker_containers(container_name_pattern)
    if all_containers:
        for container in all_containers:
            if 'exited' in container['status'].lower():
                # 检查退出代码
                try:
                    result = subprocess.run(
                        ["docker", "inspect", container['name'], "--format='{{.State.ExitCode}}'"],
                        capture_output=True, text=True
                    )
                    if result.returncode == 0:
                        exit_code = result.stdout.strip().strip("'")
                        if exit_code == "0":
                            return "completed", None
                        else:
                            return "failed", None
                except:
                    pass
    
    return "unknown", None


def check_process_status(pid):
    """检查进程状态"""
    try:
        process = psutil.Process(pid)
        return process.is_running()
    except psutil.NoSuchProcess:
        return False


def run_single_job(bash_file, routefile_number, log_root):
    """运行单个任务，改进端口管理"""
    try:
        # 分配端口
        assigned_port = find_free_port_with_lock(2000, 30000)
        
        # 设置端口环境变量
        env = os.environ.copy()
        env['CARLA_PORT'] = str(assigned_port)
        
        # 修改bash文件以使用指定端口
        with open(bash_file, 'r') as f:
            content = f.read()
        
        # 在bash文件中添加端口设置
        if '--port' not in content:
            content = content.replace('python leaderboard_evaluator_yipeng.py', 
                                     f'python leaderboard_evaluator_yipeng.py --port {assigned_port}')
        
        with open(bash_file, 'w') as f:
            f.write(content)
        
        # 修复：确保日志目录存在
        log_dir = os.path.dirname(log_root)  # 获取日志目录的父目录
        os.makedirs(log_dir, exist_ok=True)  # 创建目录（如果不存在）
        # 运行任务
        log_file = os.path.join(log_root, f"{routefile_number}.log")
        os.makedirs(os.path.dirname(log_file), exist_ok=True)  # 关键修复！
        with open(log_file, 'w') as log_f:
            process = subprocess.Popen(
                ['bash', bash_file],
                stdout=log_f,
                stderr=subprocess.STDOUT,
                env=env
            )
        
        print(f"启动任务，端口: {assigned_port}, PID: {process.pid}, 日志: {log_file}")
        return process.pid
        
    except Exception as e:
        print(f"启动任务失败: {e}")
        if 'assigned_port' in locals():
            release_port(assigned_port)
        return None


def cleanup_docker_containers(routefile_number, repetition, only_my_containers=True):
    """清理相关的Docker容器
    only_my_containers: 如果为True，只清理当前任务的容器；如果为False，清理所有相关容器
    """
    if only_my_containers:
        # 只清理当前任务的容器
        container_patterns = [
            f"carla_data_gen_{routefile_number}_Rep{repetition}"
        ]
    else:
        # 清理所有相关容器（用于强制清理）
        container_patterns = [
            f"carla_data_gen_{routefile_number}_Rep{repetition}",
            "carlayipeng",
            "carla"
        ]
    
    cleaned_count = 0
    for pattern in container_patterns:
        containers = get_running_docker_containers(pattern)
        for container in containers:
            # 如果是清理特定任务，确保容器名称精确匹配
            if only_my_containers and pattern.startswith("carla_data_gen_"):
                expected_name = f"carla_data_gen_{routefile_number}_Rep{repetition}"
                if container['name'] != expected_name:
                    continue  # 跳过不匹配的容器
            
            if stop_docker_container(container['name']):
                cleaned_count += 1
    
    if cleaned_count > 0:
        print(f"清理了 {cleaned_count} 个容器")
    
    return cleaned_count


def cleanup_completed_containers(routefile_number, repetition):
    """清理已完成任务的残留容器 - 只清理特定任务"""
    container_name_pattern = f"carla_data_gen_{routefile_number}_Rep{repetition}"
    containers = get_running_docker_containers(container_name_pattern)
    
    if containers:
        print(f"清理残留容器: {container_name_pattern}")
        cleaned_count = 0
        for container in containers:
            if stop_docker_container(container['name']):
                cleaned_count += 1
        return cleaned_count > 0
    
    return False


if __name__ == "__main__":
    repetitions = 1
    repetition_start = 0
    
    work_dir = "/data/zyp/carla_garage"
    carla_root = "/data/zyp/carla_garage/carla"
    
    # GPU配置：使用1、2、3号GPU（避开0号）
    available_gpus = [1, 2, 3]  # 可用GPU列表
    gpu_assignment = {}  # 记录每个任务使用的GPU: job_id -> gpu_id
    
    date = datetime.today().strftime("%Y_%m_%d")
    dataset_name = "garage_v2_" + date
    data_save_directory = os.path.join(work_dir, "results_Town13/data/" + dataset_name)
    log_root = f"{data_save_directory}/docker_logs"

    route_folder = os.path.join(work_dir, "data/50x36_Town13")
    
    print(f"搜索路由文件的目录: {route_folder}")
    
    routes = glob.glob(f"{route_folder}/**/*.xml", recursive=True)
    
    if len(routes) == 0:
        print(f"错误: 在 {route_folder} 中没有找到任何XML文件")
        exit(1)
    
    print(f"找到 {len(routes)} 个路由文件")
    
    random.seed(42)
    random.shuffle(routes)
    
    # 获取最大并行任务数
    try:
        with open('max_num_jobs.txt', 'r', encoding='utf-8') as f:
            max_parallel_jobs = int(f.read())
    except:
        max_parallel_jobs = 3  # 默认值
    
    print(f"最大并行任务数: {max_parallel_jobs}")
    
    agent_name = os.path.join(work_dir, "team_code/data_agent.py")
    agent_config = os.path.join(work_dir, "agent_config")
    
    # 任务管理
    all_jobs = []
    running_jobs = {}  # job_id -> (pid, start_time, job_file, result_file, routefile_number, repetition, scenario_type)
    completed_jobs = set()
    failed_jobs = {}
    
    # 准备所有任务
    for repetition in range(repetition_start, repetitions):
        for route in routes:
            town_match = re.search('Town(\\d+)', route)
            town = town_match.group(0) if town_match else "Town13"  # 默认Town13
            
            scenario_type = os.path.basename(os.path.dirname(route))
            routefile_number = os.path.basename(route).split(".")[0]
            
            save_path = f"/data/zyp/carla_garage/dataset/Routes_{scenario_type}_Repetition{repetition}"
            checkpoint_endpoint = os.path.join(work_dir, f"results_Town13/{scenario_type}/{routefile_number}_dataset_generation_result.json")
            
            Path(save_path).mkdir(parents=True, exist_ok=True)
            Path(os.path.dirname(checkpoint_endpoint)).mkdir(parents=True, exist_ok=True)
            
            job_id = f"{routefile_number}_Rep{repetition}"
            all_jobs.append((job_id, route, town, scenario_type, routefile_number, save_path, checkpoint_endpoint, repetition))
    
    print(f"总共需要运行 {len(all_jobs)} 个任务")
    
    job_index = 0
    max_retries = 3
    iteration_count = 0
    max_iterations = 50000  # 防止无限循环
    
    # 修复循环条件
    while job_index < len(all_jobs) or running_jobs:
        iteration_count += 1
        
        # 防止无限循环
        if iteration_count > max_iterations:
            print(f"警告: 达到最大迭代次数 {max_iterations}，强制退出")
            break
            
        print(f"\n=== 迭代检查 #{iteration_count} ===")
        print(f"当前状态: job_index={job_index}, 总任务数={len(all_jobs)}, 运行中任务数={len(running_jobs)}")
        
        # 1. 先检查运行中的任务状态
        # 在主循环中替换整个任务状态检查部分
        completed_this_round = []
        failed_this_round = []

        if running_jobs:
            print(f"检查 {len(running_jobs)} 个运行中任务...")
            
            for job_id, job_info in list(running_jobs.items()):
                # 安全解包
                try:
                    if len(job_info) >= 7:
                        pid = job_info[0]
                        start_time = job_info[1]
                        job_file = job_info[2]
                        result_file = job_info[3]
                        routefile_number = job_info[4]
                        repetition = job_info[5]
                        scenario_type = job_info[6]
                        assigned_port = job_info[7] if len(job_info) > 7 else None
                        assigned_gpu = job_info[8] if len(job_info) > 8 else None
                    else:
                        print(f"任务 {job_id} 信息不完整: {job_info}")
                        continue
                except Exception as e:
                    print(f"解包任务 {job_id} 信息时出错: {e}")
                    continue
                
                print(f"检查任务 {job_id}...")
                
                # 检查任务状态
                job_status, result_path = check_job_status_by_container(routefile_number, repetition, scenario_type)
                print(f"任务 {job_id} 状态检测结果: {job_status}")
                
                if job_status == "completed":
                    print(f"任务 {job_id} 完成")
                    completed_jobs.add(job_id)
                    completed_this_round.append(job_id)
                    cleanup_completed_containers(routefile_number, repetition)
                    
                    if assigned_port:
                        release_port(assigned_port)
                        print(f"释放端口: {assigned_port}")
                    
                    if job_id in gpu_assignment:
                        released_gpu = gpu_assignment.pop(job_id)
                        print(f"释放GPU: {released_gpu}")
                        
                elif job_status == "failed":
                    print(f"任务 {job_id} 失败")
                    if job_id not in failed_jobs:
                        failed_jobs[job_id] = (1, "job_failed")
                    else:
                        failed_jobs[job_id] = (failed_jobs[job_id][0] + 1, "job_failed")
                    failed_this_round.append(job_id)
                    
                    if assigned_port:
                        release_port(assigned_port)
                        print(f"释放端口: {assigned_port}")
                    
                    if job_id in gpu_assignment:
                        released_gpu = gpu_assignment.pop(job_id)
                        print(f"释放GPU: {released_gpu}")
                        
                elif job_status == "running":
                    elapsed_time = time.time() - start_time
                    if elapsed_time > 7200:
                        print(f"任务 {job_id} 超时")
                        cleanup_docker_containers(routefile_number, repetition, only_my_containers=False)
                        try:
                            os.kill(pid, signal.SIGTERM)
                            time.sleep(5)
                            if check_process_status(pid):
                                os.kill(pid, signal.SIGKILL)
                        except:
                            pass
                        
                        if job_id not in failed_jobs:
                            failed_jobs[job_id] = (1, "timeout")
                        else:
                            failed_jobs[job_id] = (failed_jobs[job_id][0] + 1, "timeout")
                        failed_this_round.append(job_id)
                        
                        if assigned_port:
                            release_port(assigned_port)
                            print(f"释放端口: {assigned_port}")
                        
                        if job_id in gpu_assignment:
                            released_gpu = gpu_assignment.pop(job_id)
                            print(f"释放GPU: {released_gpu}")
                    else:
                        print(f"任务 {job_id} 运行中 ({elapsed_time:.0f}s)")
                
                else:  # unknown
                    print(f"任务 {job_id} 状态未知")
                    if not check_process_status(pid):
                        if job_id not in failed_jobs:
                            failed_jobs[job_id] = (1, "unknown_status")
                        else:
                            failed_jobs[job_id] = (failed_jobs[job_id][0] + 1, "unknown_status")
                        failed_this_round.append(job_id)
                        
                        if assigned_port:
                            release_port(assigned_port)
                            print(f"释放端口: {assigned_port}")
                        
                        if job_id in gpu_assignment:
                            released_gpu = gpu_assignment.pop(job_id)
                            print(f"释放GPU: {released_gpu}")
                    else:
                        print(f"任务 {job_id} 状态未知但进程运行中")

        # 移除已完成的任务
        for job_id in completed_this_round + failed_this_round:
            if job_id in running_jobs:
                del running_jobs[job_id]
                print(f"从运行列表移除: {job_id}")
        
        # 2. 移除已完成/失败的任务
        for job_id in completed_this_round + failed_this_round:
            if job_id in running_jobs:
                del running_jobs[job_id]
                print(f"从运行中列表移除: {job_id}")
        
        # 3. 启动新任务（只有在有运行名额且有待处理任务时）
        new_jobs_started = 0
        # 在启动新任务的部分添加端口管理
        while len(running_jobs) < max_parallel_jobs and job_index < len(all_jobs):
            job_id, route, town, scenario_type, routefile_number, save_path, checkpoint_endpoint, repetition = all_jobs[job_index]
            
            # 跳过已完成或达到最大重试次数的任务
            if job_id in completed_jobs:
                job_index += 1
                continue
                
            if job_id in failed_jobs and failed_jobs[job_id][0] >= max_retries:
                print(f"任务 {job_id} 已达到最大重试次数，跳过")
                job_index += 1
                continue
            
            print(f"启动任务 {job_index + 1}/{len(all_jobs)}: {job_id}")
            
            # 分配端口
            try:
                assigned_port = find_free_port_with_lock(2000, 30000)
                print(f"为任务 {job_id} 分配端口: {assigned_port}")
            except RuntimeError as e:
                print(f"无法为任务 {job_id} 分配端口: {e}")
                time.sleep(10)
                continue
            
            # 清理可能存在的旧容器
            cleanup_docker_containers(routefile_number, repetition, only_my_containers=True)
            
            # 分配GPU（轮询方式）
            gpu_id = available_gpus[len(running_jobs) % len(available_gpus)]
            print(f"为任务 {job_id} 分配GPU: {gpu_id}")
            
            # 创建任务文件（传入端口和GPU）
            bash_file = make_docker_command(
                data_save_directory, work_dir, routefile_number, agent_name, 
                agent_config, route, checkpoint_endpoint, save_path, 
                assigned_port, carla_root, town, repetition, gpu_id  # 传入分配的端口和GPU
            )
            
            # 运行任务
            pid = run_single_job(bash_file, routefile_number, log_root)
            
            if pid:
                running_jobs[job_id] = (pid, time.time(), bash_file, checkpoint_endpoint, routefile_number, repetition, scenario_type, assigned_port, gpu_id)
                gpu_assignment[job_id] = gpu_id
                print(f"任务 {job_id} 启动成功，PID: {pid}, 端口: {assigned_port}, GPU: {gpu_id}")
                new_jobs_started += 1
            else:
                print(f"任务 {job_id} 启动失败")
                release_port(assigned_port)  # 释放端口
                # GPU会在下次循环时重新分配，无需记录
                if job_id not in failed_jobs:
                    failed_jobs[job_id] = (1, "start_failed")
                else:
                    failed_jobs[job_id] = (failed_jobs[job_id][0] + 1, "start_failed")
            
            job_index += 1
            time.sleep(10)  # 增加启动间隔，避免冲突
        
        if new_jobs_started > 0:
            print(f"本轮启动了 {new_jobs_started} 个新任务")
        
        # 4. 显示进度
        current_running = len(running_jobs)
        current_completed = len(completed_jobs)
        current_failed = len(failed_jobs)
        total_jobs = len(all_jobs)
        
        print(f"\n=== 进度总结 ===")
        print(f"完成: {current_completed}/{total_jobs}")
        print(f"运行中: {current_running}")
        print(f"失败: {current_failed}")
        print(f"待处理: {total_jobs - current_completed - current_failed - current_running}")
        
        if current_running > 0:
            print(f"运行中任务: {', '.join(running_jobs.keys())}")
        
        # 5. 检查是否应该退出循环
        if job_index >= len(all_jobs) and len(running_jobs) == 0:
            print("所有任务已处理完成，退出循环")
            break
        else:
            # 只有还有任务需要处理时才等待
            wait_time = 30
            print(f"等待{wait_time}秒后继续检查...")
            time.sleep(wait_time)
    
    # 最终状态检查
    print("\n=== 最终状态检查 ===")
    if running_jobs:
        print(f"警告: 仍有 {len(running_jobs)} 个任务在运行中: {list(running_jobs.keys())}")
    
    print(f"\n=== 所有任务处理完成! ===")
    print(f"总结: {len(completed_jobs)} 成功, {len(failed_jobs)} 失败")