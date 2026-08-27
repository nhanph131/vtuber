import asyncio
import random

from driver.param_driver import ParamDriver

class MotionDriver:
        
    """
    Motion layer cao hơn ParamDriver
    (blink, nod, shake head, emotion...)
    """

    def __init__(self, param_driver: ParamDriver):
        self.driver = param_driver 


    def trigger_motion(self, motions, *, priority=0, source=None):
        """
            motions: List[dict] dạng:
            [
                {
                    "param_id": "MouthOpen",
                    "segments": [
                        (0.0, 0.0),
                        (0.8, 0.4),
                        ...
                    ]
                },
                ...
            ]
            Parse và gọi push_sequence cho từng param
            motions: List[MotionSpec / dict]
            priority: dùng để override
            source: idle / emotion / reaction
            """
        for motion in motions:
            param_id = motion.get("param_id")
            segments = motion.get("segments")
            easing = motion.get("easing", "linear")

            if not param_id or not segments or len(segments) < 2:
                continue

            sequence = []

            # đảm bảo bắt đầu từ keyframe đầu
            t0, v0 = segments[0]
            sequence.append((v0, 0.0))

            for i in range(1, len(segments)):
                t_prev, _ = segments[i - 1]
                t_curr, v_curr = segments[i]
                duration = t_curr - t_prev

                if duration <= 0:
                    continue

                sequence.append((v_curr, duration))

            if sequence:
                self.driver.push_sequence(param_id, sequence, easing=easing)
                # print(sequence)




    # test motion
    def parse_curve(self, curve: dict):
        """
        Return: [(value, duration), ...]
        """
        seg = curve["Segments"]
        keyframes = []
        # print(len(seg))
        i = 0
        while i < len(seg):
            if i == 0:
                keyframes.append((seg[0], seg[1]))
                i+= 2
                continue
            
            if seg[i] == 1:
                j = 1
                while j < 6:
                    t = seg[i + j]
                    v = seg[i + j + 1]
                    keyframes.append((t, v))
                    j += 2
                i+= j
            elif seg[i] == 0:
                keyframes.append((seg[i+ 1], seg[i+ 2]))
                i+= 3

            else: print("error mark")

        result = []
        for (t0, v0), (t1, v1) in zip(keyframes, keyframes[1:]):
            result.append((v1, t1 - t0))

        return result


    

    def test_motion(self):
        motions ={
                "Target": "Parameter",
                "Id": "MouthOpen",
                "Segments": [
                    0,
                    0,
                    0,
                    0.3,
                    0,
                    1,
                    0.511,
                    0,
                    0.722,
                    0.24,
                    0.933,
                    0.5,
                    1,
                    1.189,
                    0.815,
                    1.444,
                    0.9,
                    1.7,
                    0.9,
                    1,
                    1.944,
                    0.9,
                    2.189,
                    0.1,
                    2.433,
                    0.1,
                    1,
                    2.744,
                    0.1,
                    3.056,
                    0.096,
                    3.367,
                    0.3,
                    1,
                    3.622,
                    0.467,
                    3.878,
                    1,
                    4.133,
                    1,
                    1,
                    4.344,
                    1,
                    4.556,
                    0,
                    4.767,
                    0,
                    0,
                    8,
                    0
                ]
            }
        seg = self.parse_curve(motions)

        print(seg)

        self.driver.push_sequence(
            motions["Id"],
            seg,
            easing="linear"
        )