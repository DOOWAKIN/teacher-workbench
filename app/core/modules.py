class ModuleRegistry:
    """模块注册接口。新增模块实现 name/version/register(ctx)，并在 app.main.BUILTIN_MODULES 登记。"""

    def __init__(self):
        self.modules = {}

    def register(self, module):
        if module.name in self.modules:
            raise ValueError(f"模块重复注册: {module.name}")
        self.modules[module.name] = module

    def load_all(self, ctx):
        for module in self.modules.values():
            module.register(ctx)

    def manifest(self):
        return [{"name": m.name, "version": getattr(m, "version", "1.0.0")} for m in self.modules.values()]
