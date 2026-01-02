#!/bin/bash
# Town13数据收集任务健康检查脚本

echo "╔═══════════════════════════════════════════════════════════════╗"
echo "║           Town13 任务健康检查                                  ║"
echo "╚═══════════════════════════════════════════════════════════════╝"
echo ""

# 统计Docker容器数量
docker_count=$(docker ps | grep carla | wc -l)
echo "🐳 Docker容器数量: $docker_count"

# 统计Python进程数量
python_count=$(ps aux | grep leaderboard_evaluator | grep -v grep | wc -l)
echo "🐍 Python进程数量: $python_count"

echo ""
echo "════════════════════════════════════════════════════════════════"

# 检查是否一致
if [ $docker_count -eq $python_count ]; then
    echo "✅ 状态正常：Docker容器与Python进程数量一致"
elif [ $docker_count -gt $python_count ]; then
    echo "⚠️  有孤儿容器：Docker容器 > Python进程"
    echo "   建议：手动清理孤儿容器"
    echo ""
    echo "孤儿容器列表："
    docker ps | grep carla
elif [ $docker_count -lt $python_count ]; then
    echo "⚠️  有崩溃进程：Python进程 > Docker容器"
    echo "   建议：手动清理崩溃进程"
    echo ""
    echo "Python进程列表："
    ps aux | grep leaderboard_evaluator | grep -v grep | awk '{print $2, $NF}' | grep -E "routes.*xml"
fi

echo ""
echo "════════════════════════════════════════════════════════════════"

# 显示当前运行的任务
if [ $docker_count -gt 0 ]; then
    echo "📋 当前运行的任务："
    echo ""
    docker ps --format "table {{.Names}}\t{{.Status}}" | grep carla
fi

echo ""
echo "════════════════════════════════════════════════════════════════"

# 系统资源
echo "💻 系统负载："
uptime

echo ""
echo "🎮 GPU状态："
nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total --format=csv,noheader | head -4

echo ""
echo "════════════════════════════════════════════════════════════════"
echo "检查完成！建议每1-2小时运行一次此脚本。"
echo ""

