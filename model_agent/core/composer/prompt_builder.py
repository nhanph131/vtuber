from pathlib import Path
import re
from typing import Dict, Any, Optional
from typing import List

import yaml

def _fill_partial(template: str, mapping: Dict[str, Any]) -> str:
    def repl(match):
        key = match.group(1).strip()
        if key not in mapping:
            return match.group(0)   # 🔥 giữ nguyên {{ key }}
        val = mapping[key]
        if isinstance(val, (list, tuple)):
            return "\n".join(map(str, val))
        return str(val)

    return re.sub(r"{{\s*([^}]+?)\s*}}", repl, template)

class PromptBuilder:
    """Build structured prompts from the `__data__/base_prompt.txt` template.

    Usage:
      pb = PromptBuilder()
      prompt = pb.build({
          'system_role': '...', 'identity': '...', 'expression': '...',
          'behavior': '...', 'state_snapshot': '...', 'compressed_memory': '...',
          'perception': '...', 'output_schema': '...', 'rule': '...'
      })
    """

    TEMPLATE_PATH =  Path.cwd() / "model_agent" / "llm" / "__data__" / "base_prompt.txt"

    def __init__(self, template_path: Optional[Path] = None):
        tp = template_path or self.TEMPLATE_PATH
        try:
            self.template = tp.read_text(encoding="utf-8")
        except Exception:
            self.template = ""
        self.current_tmp = self.template
        # load default prompt fields from config/__data__/prompt_fields if present,
        # otherwise fallback to the local __data__ folder
        self.defaults = self._load_prompt_fields()

    def _load_prompt_fields(self) -> Dict[str, Any]:
        # prefer project-level config under workspace: model_agent/config/__data__/prompt_fields
        workspace_config = Path.cwd() / "model_agent" / "config" / "__data__" / "prompt_fields"
        # also check repository-level config (two levels up) and local __data__
        project_root = Path(__file__).resolve().parents[2]
        repo_config = project_root / "config" / "__data__" / "prompt_fields"
        candidate_dirs = [workspace_config, repo_config, Path(__file__).parent / "__data__"]

        wanted = {"system_role", "output_schema", "rule"}
        fields: Dict[str, Any] = {}
        for d in candidate_dirs:
            if not d.exists():
                continue
            for p in sorted(d.iterdir()):
                if not p.is_file():
                    continue
                key = p.stem
                if key not in wanted:
                    continue
                try:
                    text = p.read_text(encoding="utf-8")
                except Exception:
                    continue
                suffix = p.suffix.lower()
                # Only accept plain text files (.txt)
                if suffix == ".txt":
                    fields[key] = text.strip()
                    continue
                # ignore other file types
            # stop at first directory that exists
            if fields:
                break
        return fields
        
    def fill(self, **kwargs) -> "PromptBuilder":
        self.current_tmp = _fill_partial(self.current_tmp, kwargs)
        return self  
    

    def build(self, mapping: Dict[str, Any]) -> str:
        """Build base prompt with mandatory fields and reset current state."""
        merged = dict(self.defaults or {})
        merged.update(mapping or {})

        # reset current prompt
        self.current_tmp = _fill_partial(self.current_tmp, merged)
        return self


    def fill_persona(self, *keys):
        for k in keys:
            path = Path("model_agent/persona/__data__") / f"{k}.yaml"
            if path.exists():
                raw = path.read_text(encoding="utf-8")
                self.fill(**{k: raw})
        return self

    def finalize(self) -> str:
        """
        Remove any unresolved {{ placeholders }}.
        This should ONLY be called at the very end.
        """
        self.current_tmp = re.sub(
            r"{{\s*[^}]+?\s*}}",
            "",
            self.current_tmp
        )
        return self.current_tmp.strip()

if __name__ == "__main__":
    import json
    pb = PromptBuilder()

    # 1. dựng khung cố định
    pb.build({}) \
        .fill_persona("identity", "behavior") \
        .fill(compressed_memory="HHHHH") \
        .fill(perception="KKKKKKKK") \
        .fill(state_snapshot="NNNNNNN")\
        .fill(last_conversation="hello").finalize()

    final_prompt = pb.current_tmp
    print(final_prompt)

