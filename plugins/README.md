# AgentWatch External Plugins Directory

Drop any `.py` file into this folder to extend **AgentWatch** without modifying core code.

## Adding a Custom Provider

```python
from agentwatch.core.interfaces import BaseProvider
from agentwatch.core.models import ActivitySnapshot, ProviderStatus

class MyToolProvider(BaseProvider):
    id = "my_tool"
    display_name = "My Tool"
    color = "#a855f7"

    async def probe_activity(self) -> ActivitySnapshot:
        return ActivitySnapshot(
            provider_id=self.id,
            display_name=self.display_name,
            status=ProviderStatus.IDLE,
        )

def register(registry, config):
    registry.register_provider(MyToolProvider())
```
