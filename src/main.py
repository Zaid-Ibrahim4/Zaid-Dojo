import asyncio
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "agents"))

import game_master  # noqa: E402


if __name__ == "__main__":
    asyncio.run(game_master.main())
