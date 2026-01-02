# Entry Status Error 修复总结

## 🐛 **原始错误**

```python
ValueError: Found an invalid value for 'entry_status'
```

**完整堆栈：**

```
File "/data/zyp/carla_garage/leaderboard/leaderboard/utils/statistics_manager_local.py", line 296, in save_entry_status
    raise ValueError("Found an invalid value for 'entry_status'")
ValueError: Found an invalid value for 'entry_status'
```

---

## 🔍 **错误原因分析**

### **1. 函数签名**

```python
def _register_statistics(self, route_date_string, route_index, entry_status, crash_message=""):
```

期望4个参数：
1. `route_date_string` - 路由日期字符串
2. `route_index` - 路由索引
3. `entry_status` - 状态（必须是有效值之一）
4. `crash_message` - 崩溃信息（可选）

### **2. 错误的调用（第378行）**

```python
# 错误：只传入3个参数
self._register_statistics(config.index, entry_status, crash_message)
```

**结果：**
- `config.index` → 被当作 `route_date_string` ❌
- `entry_status` ("Crashed") → 被当作 `route_index` ❌
- `crash_message` ("Simulation crashed") → 被当作 `entry_status` ❌

### **3. 为什么报错**

有效的 `entry_status` 值：

```python
ENTRY_STATUS_VALUES = ['Started', 'Finished', 'Rejected', 'Crashed', 'Invalid']
```

但是传入的是 `crash_message` = `"Simulation crashed"` ❌

`"Simulation crashed"` **不在** `ENTRY_STATUS_VALUES` 中，所以报错！

---

## ✅ **修复方案**

### **修复1：在函数开始时生成 `route_date_string`**

**原因：** 在早期错误退出时，`route_date_string` 还未定义。

**修改位置：** `_load_and_run_scenario` 函数开始处

```python
def _load_and_run_scenario(self, args, config):
    """..."""
    crash_message = ""
    entry_status = "Started"
    
    print("\n\033[1m========= Preparing {} (repetition {}) =========\033[0m".format(...))
    
    # ✅ 在函数开始就生成 route_date_string
    now = datetime.now()
    route_string = pathlib.Path(args.routes).stem + '_'
    route_string += f'route{config.index}'
    route_date_string = route_string + '_' + '_'.join(
        map(lambda x: '%02d' % x, (now.month, now.day, now.hour, now.minute, now.second))
    )
    
    # Prepare the statistics of the route
    route_name = f"{config.name}_rep{config.repetition_index}"
    self.statistics_manager.create_route_data(route_name, config.index)
```

### **修复2：修正第378行的调用**

**修改前：**

```python
entry_status, crash_message = FAILURE_MESSAGES["Simulation"]
self._register_statistics(config.index, entry_status, crash_message)  # ❌ 缺少第一个参数
```

**修改后：**

```python
entry_status, crash_message = FAILURE_MESSAGES["Simulation"]
self._register_statistics(route_date_string, config.index, entry_status, crash_message)  # ✅ 4个参数正确
```

### **修复3：移除重复的 `route_date_string` 定义**

**原因：** 已在函数开始时定义，后面不需要重复定义。

**删除的代码：**

```python
# ❌ 删除这段重复代码
now = datetime.now()
route_string = pathlib.Path(args.routes).stem + '_'
route_string += f'route{config.index}'
route_date_string = route_string + '_' + '_'.join(
    map(lambda x: '%02d' % x, (now.month, now.day, now.hour, now.minute, now.second))
)
```

---

## 🧪 **验证修复**

### **✅ 所有调用现在都正确**

```bash
$ grep -n "_register_statistics(" leaderboard_evaluator_yipeng.py | grep -v "def"

386:  self._register_statistics(route_date_string, config.index, entry_status, crash_message)  ✅
436:  result = self._register_statistics(route_date_string, config.index, entry_status, crash_message)  ✅
446:  result = self._register_statistics(route_date_string, config.index, entry_status, crash_message)  ✅
477:  result = self._register_statistics(route_date_string, config.index, entry_status, crash_message)  ✅
```

### **✅ 参数顺序正确**

| 参数位置 | 期望值 | 传入值 | 状态 |
|---------|--------|--------|------|
| 1 | `route_date_string` | `route_date_string` | ✅ |
| 2 | `route_index` | `config.index` | ✅ |
| 3 | `entry_status` | `entry_status` ("Crashed") | ✅ |
| 4 | `crash_message` | `crash_message` ("Simulation crashed") | ✅ |

### **✅ `entry_status` 值有效**

```python
# FAILURE_MESSAGES 返回的 entry_status
"Crashed"     ✅ 在 ENTRY_STATUS_VALUES 中
"Rejected"    ✅ 在 ENTRY_STATUS_VALUES 中
"Started"     ✅ 在 ENTRY_STATUS_VALUES 中
```

---

## 📊 **修复前后对比**

### **修复前（错误）**

```python
# 第372-380行
except Exception:
    print("\n\033[91mThe scenario could not be loaded:")
    print(f"\n{traceback.format_exc()}\033[0m")
    
    entry_status, crash_message = FAILURE_MESSAGES["Simulation"]
    # ❌ 参数顺序错误，缺少 route_date_string
    self._register_statistics(config.index, entry_status, crash_message)
    self._cleanup()
    return True
```

**结果：**
- `"Simulation crashed"` 被当作 `entry_status`
- `ValueError: Found an invalid value for 'entry_status'` ❌

### **修复后（正确）**

```python
# 在函数开始生成 route_date_string (第359-365行)
now = datetime.now()
route_string = pathlib.Path(args.routes).stem + '_'
route_string += f'route{config.index}'
route_date_string = route_string + '_' + '_'.join(
    map(lambda x: '%02d' % x, (now.month, now.day, now.hour, now.minute, now.second))
)

# 第380-388行
except Exception:
    print("\n\033[91mThe scenario could not be loaded:")
    print(f"\n{traceback.format_exc()}\033[0m")
    
    entry_status, crash_message = FAILURE_MESSAGES["Simulation"]
    # ✅ 参数完整且顺序正确
    self._register_statistics(route_date_string, config.index, entry_status, crash_message)
    self._cleanup()
    return True
```

**结果：**
- `"Crashed"` 正确传入 `entry_status` ✅
- 不再报错 ✅

---

## 🚀 **现在可以正常运行**

```bash
cd /data/zyp/carla_garage
python collect_dataset_slurm_yipeng2.py
```

### **预期行为**

1. ✅ 脚本正常启动
2. ✅ GPU正确分配（1、2、3号）
3. ✅ 路由统计正确保存
4. ✅ 不再出现 `entry_status` 错误

---

## 📝 **修改文件清单**

| 文件 | 行数 | 修改内容 | 状态 |
|------|------|----------|------|
| `leaderboard_evaluator_yipeng.py` | 359-365 | 添加提前生成 `route_date_string` | ✅ |
| `leaderboard_evaluator_yipeng.py` | 386 | 添加 `route_date_string` 参数 | ✅ |
| `leaderboard_evaluator_yipeng.py` | 394-400 | 移除重复的 `route_date_string` 定义 | ✅ |
| 语法检查 | - | Python编译通过 | ✅ |

---

## 🎉 **修复完成！**

所有的参数传递错误已修复。现在：

1. ✅ `route_date_string` 在函数开始时就生成
2. ✅ 所有 `_register_statistics` 调用都传入4个正确参数
3. ✅ `entry_status` 值始终有效
4. ✅ 不会再出现 `ValueError`

**可以开始数据收集了！** 🚀

