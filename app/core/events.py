from collections import defaultdict
import traceback


class EventBus:
    """模块间通过事件解耦；监听器异常只写日志，不阻断主业务事务。"""

    def __init__(self):
        self.listeners = defaultdict(list)

    def on(self, event, handler):
        self.listeners[event].append(handler)

    def emit(self, event, payload=None):
        errors = []
        for handler in self.listeners[event]:
            try:
                handler(payload or {})
            except Exception:
                errors.append(traceback.format_exc())
        return errors
