import sys
import importlib

def debug_carla_data_provider():
    print("=== 开始 CarlaDataProvider 调试 ===")
    
    try:
        # 尝试导入 CarlaDataProvider
        from srunner.scenariomanager.carla_data_provider import CarlaDataProvider
        
        print("✅ 成功导入 CarlaDataProvider")
        print(f"模块路径: {CarlaDataProvider.__module__}")
        print(f"类: {CarlaDataProvider}")
        
        # 检查类属性
        print(f"\n🔍 检查类属性:")
        print(f"类字典中的active_scenarios: {'active_scenarios' in CarlaDataProvider.__dict__}")
        print(f"hasattr检查: {hasattr(CarlaDataProvider, 'active_scenarios')}")
        
        # 尝试访问属性
        try:
            scenarios = CarlaDataProvider.active_scenarios
            print(f"✅ active_scenarios值: {scenarios}")
            print(f"类型: {type(scenarios)}")
            print(f"长度: {len(scenarios)}")
        except AttributeError as e:
            print(f"❌ AttributeError: {e}")
            # 手动添加属性
            CarlaDataProvider.active_scenarios = []
            print("🛠️ 已手动设置 active_scenarios = []")
            
        # 列出所有类属性
        print(f"\n📋 所有类属性:")
        for key, value in CarlaDataProvider.__dict__.items():
            if not key.startswith('__'):
                print(f"  {key}: {value}")
                
    except ImportError as e:
        print(f"❌ 导入错误: {e}")
        print("\n🔄 尝试其他导入路径...")
        
        # 尝试其他可能的导入路径
        import_paths = [
            'scenariomanager.carla_data_provider',
            'leaderboard.autoagents.carla_data_provider', 
            'carla_data_provider'
        ]
        
        for path in import_paths:
            try:
                module = importlib.import_module(path)
                CarlaDataProvider = getattr(module, 'CarlaDataProvider')
                print(f"✅ 从 {path} 导入成功")
                break
            except (ImportError, AttributeError):
                print(f"❌ 无法从 {path} 导入")
        else:
            print("❌ 所有导入尝试都失败")
            
    print("\n=== 调试结束 ===")

if __name__ == "__main__":
    debug_carla_data_provider()