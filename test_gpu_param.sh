#!/bin/bash
# 测试GPU参数是否正确传递

echo "=== 测试GPU参数传递 ==="
echo ""

# 创建一个最小测试脚本
cat > /tmp/test_leaderboard_args.py << 'EOF'
import sys
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('--docker', type=str, default='')
parser.add_argument('--docker-name', type=str, default='')
parser.add_argument('--gpu', type=str, default='0')
parser.add_argument('--port', type=int, default=2000)
parser.add_argument('--routes', type=str, default='')
parser.add_argument('--agent', type=str, default='')

try:
    arguments = parser.parse_args()
    print(f"✅ 参数解析成功!")
    print(f"  GPU: {arguments.gpu}")
    print(f"  Port: {arguments.port}")
    print(f"  Docker: {arguments.docker}")
    sys.exit(0)
except Exception as e:
    print(f"❌ 参数解析失败: {e}")
    sys.exit(1)
EOF

echo "测试1: 使用等号格式 --gpu=1"
python /tmp/test_leaderboard_args.py --gpu=1 --port=2500

echo ""
echo "测试2: 使用空格格式 --gpu 2"
python /tmp/test_leaderboard_args.py --gpu 2 --port 2600

echo ""
echo "测试3: 默认值（不指定GPU）"
python /tmp/test_leaderboard_args.py --port 2700

rm /tmp/test_leaderboard_args.py
echo ""
echo "=== 测试完成 ==="

