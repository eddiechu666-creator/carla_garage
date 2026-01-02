#!/bin/bash

echo "=== 监控Docker容器启动情况 ==="
echo ""
echo "正在监控新任务的Docker启动..."
echo "按 Ctrl+C 停止监控"
echo ""

while true; do
    clear
    echo "════════════════════════════════════════════════════════"
    echo "       Docker容器启动监控 ($(date '+%H:%M:%S'))"
    echo "════════════════════════════════════════════════════════"
    echo ""
    
    # 统计
    python_count=$(ps aux | grep "leaderboard_evaluator_yipeng.py" | grep -v grep | wc -l)
    docker_count=$(docker ps | grep carla_data_gen | wc -l)
    
    echo "📊 统计:"
    echo "  • Python进程: $python_count 个"
    echo "  • Docker容器: $docker_count 个"
    echo ""
    
    if [ $docker_count -lt $python_count ]; then
        echo "⚠️  有 $((python_count - docker_count)) 个任务的Docker未启动（正在启动中...）"
        echo ""
    fi
    
    # 显示运行中的任务
    echo "🔄 运行中的任务:"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    ps aux | grep "leaderboard_evaluator_yipeng.py" | grep -v grep | while read line; do
        pid=$(echo $line | awk '{print $2}')
        route=$(echo $line | grep -oP '(?<=50x36_Town13/)[^/]+/[0-9_]+' | head -1)
        port=$(echo $line | grep -oP '(?<=--port=)[0-9]+' | head -1)
        elapsed=$(ps -p $pid -o etime= 2>/dev/null | xargs)
        
        # 检查是否有Docker容器
        docker_status=$(docker ps | grep "$port" | grep -o "Up.*" || echo "❌ Docker未启动")
        
        echo "  • $route (PID: $pid, 端口: $port)"
        echo "    运行时间: $elapsed | 容器: $docker_status"
    done
    echo ""
    
    # 显示Docker容器详情
    echo "🐳 Docker容器详情:"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    docker ps | grep carla_data_gen | awk '{print "  • "$NF" (端口: "$NF") | 状态: "$5" "$6" "$7}'
    if [ $docker_count -eq 0 ]; then
        echo "  无运行中的容器"
    fi
    echo ""
    
    # 提示
    echo "💡 期望看到："
    echo "  ⏳ 容器已启动，等待端口就绪... (XXs/180s)"
    echo "  ✅ CARLA服务器在端口 XXXXX 已就绪（耗时 XXXs）"
    echo ""
    echo "如果3分钟后Docker数量还是不匹配，说明启动可能有问题"
    
    sleep 5
done

