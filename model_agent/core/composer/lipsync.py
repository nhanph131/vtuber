import re
from g2p_en import G2p


class LipSyncEngine:
    def __init__(self):
        self.g2p = G2p()

        # ARPAbet → Viseme
        self.map = {
            # ===== VOWELS =====
            "AA": "ai", "AE": "ai", "AH": "ai", "AY": "ai",
            "EH": "ai", "ER": "ai", "EY": "ai",

            "IH": "i", "IY": "i",

            "AO": "o", "OW": "o", "OY": "o",

            "UH": "u", "UW": "u",

            # ===== LIPS CLOSED =====
            "M": "mbp", "B": "mbp", "P": "mbp",

            # ===== TEETH =====
            "F": "fv", "V": "fv",

            # ===== SIBILANT =====
            "S": "sz", "Z": "sz",

            # ===== TONGUE =====
            "T": "tdth", "D": "tdth", "TH": "tdth", "DH": "tdth",

            # ===== AIR =====
            "CH": "chjsh", "JH": "chjsh", "SH": "chjsh", "ZH": "chjsh",

            # ===== LIQUID =====
            "L": "l",
            "R": "r",

            # ===== ROUND =====
            "W": "wq",

            # ===== SPECIAL =====
            "HH": "ai",
            "N": "ai",
            "NG": "ai",
            "K": "ai",
            "G": "ai",
            "Y": "i",
        }

    def normalize(self, phoneme):
        return re.sub(r"\d", "", phoneme)

    def text_to_phonemes(self, text):
        return self.g2p(text)

    def phonemes_to_visemes(self, phonemes):
        visemes = []

        for p in phonemes:
            # ❌ bỏ space → không tạo sil
            if p == " ":
                continue

            p = self.normalize(p)

            viseme = self.map.get(p)

            # ✅ fallback mềm
            if viseme is None:
                viseme = "ai"

            visemes.append(viseme)

        return visemes

    def build_timeline(self, visemes, speech_rate=1.0):
        timeline = []

        if not visemes:
            return timeline

        # 🔥 trọng số thời lượng theo loại âm
        def get_weight(v):
            if v in {"ai", "i", "o", "u"}:
                return 1.6   # vowel dài hơn
            elif v == "sil":
                return 0.5
            else:
                return 1.0

        weights = [get_weight(v) for v in visemes]

        # base time per unit (tự chỉnh feel nhanh/chậm)
        base_unit = 0.12 / speech_rate   # 0.12s/phoneme là mức ổn cho VTuber

        t = 0.0

        for v, w in zip(visemes, weights):
            dur = base_unit * w

            timeline.append({
                "phoneme": v,
                "start": round(t, 3),
                "end": round(t + dur, 3),
                "strength": 1.0 if v != "sil" else 0.6
            })

            t += dur

        return timeline

    def merge_visemes(self, timeline):
        merged = []

        for item in timeline:
            if not merged:
                merged.append(item)
                continue

            last = merged[-1]

            if last["phoneme"] == item["phoneme"]:
                last["end"] = item["end"]
            else:
                merged.append(item)

        return merged

    def text_to_timeline(self, text, speech_rate=1.0):
        phonemes = self.text_to_phonemes(text)
        visemes = self.phonemes_to_visemes(phonemes)

        timeline = self.build_timeline(visemes, speech_rate)
        timeline = self.merge_visemes(timeline)

        return timeline


if __name__ == "__main__":
    engine = LipSyncEngine()
    text = "Indeed, a cat can bring a delightful touch of companionship to one's day. Let us imagine a cozy corner filled with soft cushions and a furry friend curled up beside you?"

    print("Phonemes:", engine.text_to_phonemes(text))
    print("Visemes:", engine.phonemes_to_visemes(engine.text_to_phonemes(text)))
    print("Timeline:", engine.text_to_timeline(text, speech_rate=1.0))