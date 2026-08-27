import json
import aiohttp
import asyncio

import os
from pathlib import Path
from dotenv import load_dotenv

from model_agent.core.composer.prompt_builder import PromptBuilder


env_path = Path(__file__).resolve().parent.parent / '__data__' / '.env'
load_dotenv(dotenv_path=env_path)

_URL_LOCAL = os.getenv("URL_LOCAL")
_URL_PUBLIC = os.getenv("URL_PUBLIC")
_KEY = os.getenv("KEY")


class LMClient:
    def __init__(self, url=_URL_PUBLIC):
        self.url = url
        self.api_key = _KEY

    async def require_instruct_async(self, text: str) -> str:
        payload = {
            "model": "qwen2.5-awq",
            "stream": True,
            "max_tokens": 1500,
            "messages": [
                {"role": "user", "content": text}
            ],
            "temperature": 0.7,
        }

        output: list[str] = []

        # 🔥 QUAN TRỌNG: tắt timeout tổng
        timeout = aiohttp.ClientTimeout(total=None)
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(self.url, json=payload, headers=headers) as resp:
                    resp.raise_for_status()

                    async for raw in resp.content:
                        line = raw.decode("utf-8").strip()

                        if not line or not line.startswith("data:"):
                            continue

                        data = line[5:].strip()
                        if data == "[DONE]":
                            break

                        chunk = json.loads(data)
                        delta = chunk["choices"][0]["delta"]

                        if "content" in delta:
                            token = delta["content"]
                            output.append(token)

                            # optional realtime stream
                            print(token, end="", flush=True)

        except asyncio.CancelledError:
            # task bị cancel → im lặng
            return ""

        except asyncio.TimeoutError:
            print("[LMClient] timeout")
            return ""

        except Exception as e:
            print("[LMClient] error:", e)
            return ""

        # 🔥 CHỈ return khi GEN XONG
        return "".join(output)


async def main():
    pb = PromptBuilder()
    lm = LMClient()
    
    mem = "Identity:" \
            "- Agent identity: I am Cyrene, a cute elf"\
            "- Agent persona: speaks politely and with humor."\
            "Emotional context:" \
            "- User don't want to interact with me."\
            "- User said they really hate me."\
            "- User expressed negative sentiment towards me."\
            "- User was pleasantly surprised by the update."\
            "- The user expressed a disturbing message."\
            "- Be more cautious when interacting with the user."
    per = "User input: \n Environment: night \n Time since last talk: 1 min \n Current time (UTC): 2026-01-28T14:32:00Z \n Timezone: UTC+7"
    sta = "focus_level: 0.8, certainty: 0.75, curiosity: 0.7, valence: -0.8, arousal: 0.1, affinity: 0.9, stress: 1.0, fatigue: 0.1, politeness: 0.9, assertiveness: 0.1, empathy: 0.8, energy_level: 0.9"
    x = pb.build({})\
            .fill_persona({"identity", "behavior"})\
            .fill(compressed_memory=mem)\
            .fill(state_snapshot=sta)\
            .fill(perception=per).finalize()
    
    await lm.require_instruct_async(x)

if __name__ == "__main__":
    asyncio.run(main())
