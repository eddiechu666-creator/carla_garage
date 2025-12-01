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


def make_docker_command(data_save_root, code_dir, route_file_number, agent_name, route_file, checkpoint_endpoint, save_path, seed, carla_root, town, repetition):
    jobfile = f"{data_save_root}/start_files/{route_file_number}_Rep{repetition}.sh"
    # create folder
    Path(jobfile).parent.mkdir(parents=True, exist_ok=True)
    
    # 根据提供的环境变量设置
    work_dir = "/data/zyp/carla_garage"
    carla_root = "/data/zyp/carla_garage/carla"
    
    # 设置环境变量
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
        'TEAM_AGENT': '/data/zyp/carla_garage/team_code/data_agent.py',
        'CHALLENGE_TRACK_CODENAME': 'MAP',
        'ROUTES': route_file,
        'TM_SEED': str(seed),
        'CHECKPOINT_ENDPOINT': checkpoint_endpoint,
        'TEAM_CONFIG':'/data/zyp/carla_garage/agent_config',
        'RESUME': '1'
    }
    
    # 构建环境变量字符串
    env_string = ' '.join([f'export {k}="{v}"' for k, v in env_vars.items()])
    
    docker_template = f"""#!/bin/bash
# 设置环境变量
{env_string}

# 额外的PYTHONPATH设置（根据提供的环境变量）
export PYTHONPATH="{carla_root}/PythonAPI/carla/":"{work_dir}/scenario_runner_autopilot":"{work_dir}/leaderboard":$PYTHONPATH


echo "CARLA_ROOT: $CARLA_ROOT"
echo "WORK_DIR: $WORK_DIR"
echo "SAVE_PATH: $SAVE_PATH"
echo "TOWN: $TOWN"
echo "REPETITION: $REPETITION"
echo "FREE_STREAMING_PORT: $FREE_STREAMING_PORT"
echo "FREE_WORLD_PORT: $FREE_WORLD_PORT"
echo "TM_PORT: $TM_PORT"

# 运行评估器
cd {work_dir}
python leaderboard_evaluator_yipeng.py \\
    --routes=$ROUTES \\
    --track MAP \\
    --checkpoint=$CHECKPOINT_ENDPOINT \\
    --agent=$TEAM_AGENT \\
    --agent-config=$TEAM_CONFIG \\
    --docker carlayipeng:0.9.15 \\
    --resume 1 \\

# 保存退出代码
EXIT_CODE=$?

# 停止CARLA服务器
kill $CARLA_PID 2>/dev/null || true
sleep 10
# 确保进程被终止
kill -9 $CARLA_PID 2>/dev/null || true

exit $EXIT_CODE
"""

    with open(jobfile, "w", encoding="utf-8") as f:
        f.write(docker_template)
    
    # 赋予执行权限
    os.chmod(jobfile, 0o755)
    return jobfile


def get_running_processes(process_name_pattern):
    """获取正在运行的进程"""
    running_processes = []
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if proc.info['cmdline'] and any(process_name_pattern in ' '.join(proc.info['cmdline']) for cmd_arg in proc.info['cmdline'] if cmd_arg):
                running_processes.append(proc.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return running_processes


def check_process_status(pid):
    """检查进程状态"""
    try:
        process = psutil.Process(pid)
        return process.is_running()
    except psutil.NoSuchProcess:
        return False


def terminate_process(pid):
    """终止进程"""
    try:
        process = psutil.Process(pid)
        process.terminate()
        process.wait(timeout=10)
    except (psutil.NoSuchProcess, psutil.TimeoutExpired):
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass


def get_last_line_from_file(filepath):
    """从文件获取最后一行"""
    try:
        with open(filepath, "rb") as f:
            try:
                f.seek(-2, os.SEEK_END)
                while f.read(1) != b"\n":
                    f.seek(-2, os.SEEK_CUR)
            except OSError:
                f.seek(0)
            last_line = f.readline().decode()
    except:
        last_line = ""
    return last_line


def check_logs_for_errors(logroot, routefile_number):
    """检查日志文件中的错误"""
    logfile_path = os.path.join(logroot, f"run_files/logs/qsub_out{routefile_number}.log")
    last_line = get_last_line_from_file(logfile_path)
    
    errors_to_check = [
        "Actor" in last_line and "not found!" in last_line,
        "Watchdog exception - Timeout" in last_line,
        "Engine crash handling finished; re-raising signal 11" in last_line,
        "Carla server crashed" in last_line,
        "Connection failed" in last_line
    ]
    
    return any(errors_to_check)


def run_single_job(job_file, routefile_number, logroot):
    """运行单个任务"""
    # 创建日志目录
    os.makedirs(os.path.join(logroot, "run_files/logs"), exist_ok=True)
    
    stdout_log = os.path.join(logroot, f"run_files/logs/qsub_out{routefile_number}.log")
    stderr_log = os.path.join(logroot, f"run_files/logs/qsub_err{routefile_number}.log")
    
    print(f"Starting job: {routefile_number}")
    
    # 运行任务
    with open(stdout_log, "w") as out_file, open(stderr_log, "w") as err_file:
        process = subprocess.Popen(
            ["bash", job_file],
            stdout=out_file,
            stderr=err_file
        )
    
    return process.pid


def wait_for_jobs_to_finish(max_parallel_jobs, job_name_pattern):
    """等待任务完成"""
    while True:
        running_jobs = get_running_processes(job_name_pattern)
        currently_running = len(running_jobs)
        
        if currently_running < max_parallel_jobs:
            break
        
        print(f"{currently_running}/{max_parallel_jobs} jobs are running...")
        time.sleep(10)


def get_max_parallel_jobs():
    """获取最大并行任务数"""
    try:
        with open('max_num_jobs.txt', 'r', encoding='utf-8') as f:
            return int(f.read())
    except:
        return 1  # 默认值


if __name__ == "__main__":
    repetitions = 1
    repetition_start = 0
    job_name = "collect"
    
    # 使用环境变量中的路径
    work_dir = "/data/zyp/carla_garage"
    carla_root = "/data/zyp/carla_garage/carla"
    code_root = work_dir
    
    date = datetime.today().strftime("%Y_%m_%d")
    dataset_name = "garage_v2_" + date
    root_folder = "results/data/"
    data_save_directory = os.path.join(work_dir, root_folder + dataset_name)
    log_root = f"{data_save_directory}/docker_logs"

    route_folder = os.path.join(work_dir, "data/50x38_Town12/Accident")
    
    # 查找所有.xml文件
    routes = glob.glob(f"{route_folder}/**/*.xml", recursive=True)
    
    # 随机打乱路由
    random.seed(42)
    random.shuffle(routes)
    
    seed_counter = 1000000 * repetition_start - 1
    num_routes = len(routes)
    
    # 创建必要的目录
    os.makedirs(data_save_directory, exist_ok=True)
    os.makedirs(log_root, exist_ok=True)
    
    max_parallel_jobs = get_max_parallel_jobs()
    running_jobs = {}  # job_id: (process_pid, job_file, result_file, resubmit_count)
    job_counter = 0
    
    for repetition in range(repetition_start, repetitions):
        for route in routes:
            seed_counter += 1
            
            # 从路径中提取town信息
            town_match = re.search('Town(\\d+)', route)
            town = town_match.group(0) if town_match else "Town12"  # 默认使用Town12
            
            scenario_type = os.path.basename(os.path.dirname(route))
            routefile_number = os.path.basename(route).split(".")[0]
            
            # 根据SAVE_PATH模式设置保存路径
            save_path = f"/data/zyp/carla_garage/dataset/Routes_{scenario_type}_Repetition{repetition}"
            checkpoint_endpoint = os.path.join(work_dir, f"results/{scenario_type}/{routefile_number}_dataset_generation_result.json")
            
            Path(save_path).mkdir(parents=True, exist_ok=True)
            agent = os.path.join(work_dir, "team_code/data_agent.py")
            
            # 创建Docker任务文件
            bash_file = make_docker_command(
                data_save_directory, code_root, routefile_number, agent, route,
                checkpoint_endpoint, save_path, seed_counter, carla_root, town, repetition
            )
            
            # 等待直到有可用的并行槽位
            while len(running_jobs) >= max_parallel_jobs:
                print(f"{len(running_jobs)}/{max_parallel_jobs} jobs are running...")
                time.sleep(10)
                
                # 检查已完成或失败的任务
                completed_jobs = []
                for job_id, (pid, job_file, result_file, resubmit_count) in running_jobs.items():
                    if not check_process_status(pid):
                        # 进程已结束，检查是否需要重新提交
                        completed_jobs.append(job_id)
                
                for job_id in completed_jobs:
                    del running_jobs[job_id]
            
            # 运行任务
            pid = run_single_job(bash_file, routefile_number, log_root)
            job_id = f"{routefile_number}_{repetition}"
            running_jobs[job_id] = (pid, bash_file, checkpoint_endpoint, 0)
            
            job_counter += 1
            print(f"Submitted job {job_counter}/{num_routes}: {routefile_number} (Town: {town})")
            
            time.sleep(5)  # 避免端口冲突
    
    # 监控任务状态并重新提交失败的任务
    while running_jobs:
        print(f"{len(running_jobs)} jobs still running...")
        time.sleep(30)
        
        completed_jobs = []
        for job_id, (pid, job_file, result_file, resubmit_count) in list(running_jobs.items()):
            if not check_process_status(pid):
                # 进程已结束
                completed_jobs.append(job_id)
                
                # 检查是否需要重新提交
                need_resubmit = False
                max_resubmit = 3
                
                if resubmit_count < max_resubmit:
                    # 检查结果文件
                    if os.path.exists(result_file):
                        try:
                            with open(result_file, "r", encoding="utf-8") as f_result:
                                evaluation_data = json.load(f_result)
                            
                            progress = evaluation_data.get("_checkpoint", {}).get("progress", [])
                            if len(progress) < 2 or progress[0] < progress[1]:
                                need_resubmit = True
                            else:
                                records = evaluation_data.get("_checkpoint", {}).get("records", [])
                                for record in records:
                                    if record.get("scores", {}).get("score_route", 0) <= 0.00000000001:
                                        need_resubmit = True
                                    status = record.get("status", "")
                                    if any(fail_msg in status for fail_msg in ["Failed", "crashed", "couldn't be set up"]):
                                        need_resubmit = True
                        except:
                            need_resubmit = True
                    else:
                        need_resubmit = True
                
                if need_resubmit:
                    # 重新提交任务
                    routefile_number = job_id.split("_")[0]
                    print(f"Resubmitting job {routefile_number} (attempt {resubmit_count + 1})")
                    
                    # 等待可用槽位
                    while len(running_jobs) >= max_parallel_jobs:
                        time.sleep(10)
                    
                    pid = run_single_job(job_file, routefile_number, log_root)
                    running_jobs[job_id] = (pid, job_file, result_file, resubmit_count + 1)
                else:
                    print(f"Job {job_id} completed successfully")
                    completed_jobs.append(job_id)
        
        # 移除已完成的任务
        for job_id in completed_jobs:
            if job_id in running_jobs:
                del running_jobs[job_id]
    
    print("All jobs completed!")