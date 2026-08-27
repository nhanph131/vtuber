import time
import random
from collections import deque

from model_agent.core.composer.parser import Parser
from model_agent.core.composer.prompt_builder import PromptBuilder
from model_agent.llm.llm_client import LMClient
from model_agent.memory.core.memory_manager import MemoryManager
from model_agent.memory.model.memory_bias import MemoryBias
from model_agent.perception.core.perception_manager import PerceptionManager
from model_agent.state.core.state_manager import StateManager
from model_agent.vtube_controller.core.orchestrator import VTubeOrchestrator


class Agent:
    def __init__(self, perception, memory, state, llm, vtube):
        self.perception = perception
        self.memory = memory
        self.state = state
        self.llm = llm
        self.vtube = vtube

        self.last_interaction = time.time()
        self.mode = "idle"

        self._pending_perception = False
        self._idle_timer = 0.0
        self._idle_interval = 5.0  # giây

        self._current_task: asyncio.Task | None = None
        self._task_finishing = False
        
        self._last_conversation = deque(maxlen=8)



    @classmethod
    async def create_default(cls):
        # vtube = await VTubeOrchestrator.create_with_event_loop()

        return cls(
            perception=PerceptionManager(),
            memory=MemoryManager(),
            state=StateManager(),
            llm=LMClient(),
            vtube=None,
        )

    # ===== PERIODIC TICK =====
    def tick(self, dt):
        self.state.apply_decay_seconds(dt)

        # đang chạy hoặc đang finishing → KHÔNG quyết định mới
        if self._current_task:
            if not self._current_task.done() or self._task_finishing:
                if self.perception.poll():
                    self._pending_perception = True
                return

            # task xong hoàn toàn
            self._current_task = None

        if self._pending_perception:
            self._pending_perception = False
            self.mode = "react"
            self._cancel_idle()
            self._current_task = asyncio.create_task(self._react())
            return

        if self.perception.poll():
            self.mode = "react"
            self._cancel_idle()
            self._current_task = asyncio.create_task(self._react())
            return

        if self._should_think():
            if self.mode  == "think":
                return
            self.mode = "think"
            self._cancel_idle()
            self._current_task = asyncio.create_task(self._think())
            return

        self._idle(dt)




    # ===== CORE BEHAVIORS =====
    async def _react(self): 
        try:
            prompt = self._build_prompt()
            print("Response >>>")
            result = await self.llm.require_instruct_async(prompt)
            self._parse_output(result)
        finally:
            self.last_interaction = time.time()
            self.mode = "idle"
            self._task_finishing = False


    async def _think(self):
        try:
            prompt = self._build_prompt()
            print("Thinking >>>")
            result = await self.llm.require_instruct_async(prompt)
            self._parse_output(result)
        finally:
            self.last_interaction = time.time()
            self.mode = "idle"
            self._task_finishing = False


    def _idle(self, dt: float):
        # self._idle_timer += dt

        # if self._idle_timer < self._idle_interval:
        #     return

        # self._idle_timer = 0.0

        # presets = [
        #     'neutral',
        #     'idle',
        #     'listening',
        #     'talking',
        #     'sleepy',
        #     'shake_head'
        # ]

        # preset = random.choice(presets)
        # self.vtube.presets_start()
        # self.vtube.presets_change(preset)
        pass

    def _cancel_idle(self):
        # self.vtube.presets_change('blink')
        pass
    
    # ===== DECISION GATES =====
    # def _should_respond(self, perception):
    #     if perception.salience > 0.6:
    #         return True
    #     if self.state.energy < 0.2:
    #         return False
    #     return random.random() < self.state.social_drive

    def _should_think(self):
        idle_time = time.time() - self.last_interaction
        

        if idle_time < random.randint(300,450):
            return False
        if self.state.current_state.energy_level < 0.3:
            return False
        self.memory.auto_clean()
        return True

    # ===== PROMPT & PARSE =====
    def _build_prompt(self):

        _bias = MemoryBias(fact=0, preference=0.1, episodic=0.1, emotional=0.5, interaction=0.1, top_k=20)
    
        if self.mode == "react":
            _per_prompt = self.perception.build_prompt(isUser=True)
            _user_input = self.perception.get_user_input()

            self.append_conversation("user", _user_input)
        else: _per_prompt = self.perception.build_prompt(isUser=False)

        _mem_prompt = self.memory.retrieve(_per_prompt, _bias)
        _sta_prompt = self.state.compress_to_prompt()

        _con_prompt = self.build_recent_dialogue()
        pb = PromptBuilder()
        prompt= pb.build({}) \
            .fill_persona('identity', 'behavior', 'expression')\
            .fill(compressed_memory=_mem_prompt) \
            .fill(perception=_per_prompt)\
            .fill(state_snapshot=_sta_prompt)\
            .fill(last_conversation=_con_prompt).finalize()
        print(prompt)
        return prompt
    def _parse_output(self, output):
        # assume structured output
        ps = Parser(output)
        _mem = ps.get_memory_writes()
        _sta = ps.get_state_update()
        _rep = ps.get_speech_text()
        _bod = ps.get_body_actions()
        _exp = ps.get_expression()
        
        vtube_payload = self.feed_vtube(_bod, _exp, _rep)
        
        # self.vtube.process_payload(vtube_payload)

        self.append_conversation("you", _rep)
        
        if _mem:
            try:
                self.memory.parse_and_save(_mem)
            finally:
                print("save okay!")
        
        if _sta:
            try:
                self.state.update_state(_sta)
            finally:
                print("state okay!")
        
        if _rep:
            print("reply okay!")
            print(_rep)

    def append_conversation(self, role, text):
        self._last_conversation.append({
            "role": role,
            "text": text
        })

    def build_recent_dialogue(self):
        lines = []
        for m in self._last_conversation:
            prefix = "User" if m["role"] == "user" else "You"
            lines.append(f"{prefix}: {m['text']}")
        return "\n".join(lines)

    def to_phoneme(self, text):
        # giả lập chuyển text → phoneme
        from model_agent.core.composer.lipsync import LipSyncEngine
        engine = LipSyncEngine()
        timeline = engine.text_to_timeline(text, speech_rate=1.0)
        return timeline
    
    # tạo feeding cho vts
    def feed_vtube(self, body_actions, expression, speech_text):
        return {
            "body": body_actions,
            "expression": expression,
            "viseme": self.to_phoneme(speech_text)
        }


    async def shutdown(self):
        print("Agent shutting down...")

        # cancel LLM task nếu còn
        if self._current_task and not self._current_task.done():
            self._current_task.cancel()
            try:
                await self._current_task
            except asyncio.CancelledError:
                pass

        # save state
        self.state.save_state_snapshot()
        # self.memory.flush()
        # self.perception.flush()

        # # stop vtube
        await self.vtube.shutdown()

        print("Agent saved & shutdown cleanly")

import asyncio
import asyncio
import time

async def main():
    agent = await Agent.create_default()
    last = time.monotonic()

    try:
        while True:
            now = time.monotonic()
            dt = now - last
            last = now

            agent.tick(dt)
            await asyncio.sleep(1)

    except KeyboardInterrupt:
        print("Ctrl+C received")

    finally:
        print("Shutting down agent...")
        await agent.shutdown()



if __name__ == "__main__":
    asyncio.run(main())
