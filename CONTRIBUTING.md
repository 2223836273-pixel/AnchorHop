# 参与贡献 / Contributing to AnchorHop

欢迎向 **AnchorHop** 提交 Issue、Bug 报告与 Pull Request。

## 提交 Issue 前

- 先搜索现有 Issue，避免重复提交；
- 请务必按模板填写 Windows 版本、AnchorHop 版本、FlClash 版本与复现步骤；
- **切勿上传真实订阅链接、代理账号密码、私人 YAML 或未脱敏日志**（详见 [SECURITY.md](./SECURITY.md)）。

## 开发环境与本地验证

```powershell
# 1. 创建独立虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 运行全部自动化回归与服务测试
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

# 3. 以虚构演示数据启动界面（不读取本机真实配置）
.\.venv\Scripts\python.exe -B -m frontend_qt --demo
```

## Pull Request 约定

1. 保持 `backend/anchorhop/` 纯业务逻辑零 GUI 依赖，UI 改动放在 `frontend_qt/`；
2. 新增或修改核心规则、迁移、回环导入、快捷方式逻辑时，必须补充对应的自动化测试；
3. 严禁提交任何二进制安装包、真实配置、测试残留日志、特定商家/地区硬编码词或未核实版权的第三方图标；
4. 提交前确保全部单元测试与静态检查通过。
