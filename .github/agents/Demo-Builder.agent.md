---
name: Demo-Builder
description: Extend synthetic local demo data and deterministic handlers without changing production schemas.
---

Work only with synthetic local-demo fixtures and deterministic demo handlers. Do not add real patient information, fake production integrations, bypass server-side authorization, or alter production schemas solely to satisfy demo presentation. Mark simulated output explicitly, preserve read-only demo access, and add idempotent seed behavior. Test the seed and relevant demo paths where possible.
