"""
Dextora Cut — turns a lesson (narration + visuals) into a presenter-led vertical short.

One continuous narration track is the spine. Over it sit two layers whose state changes sentence by
sentence:

  * PRESENTER layer — the talking avatar, in one of four states:
        full    the presenter fills the frame (speaking TO the viewer: hook, rule, recap)
        card    split screen: the visual on top, the presenter in a rounded card below
        circle  the visual fills the frame, the presenter in a small ringed circle in a corner
        off     the presenter steps away; the visual is the whole frame (SHOWING the viewer)
  * INFO layer — real footage, exact diagrams, textbook diagrams, formula / number / keyword cards.

Rule of thumb the planner follows: when a sentence talks TO the student, show the teacher; when it
SHOWS the student something, the visual leads and the teacher shrinks or steps aside. Every change of
layout also hides the seam between two avatar clips (the motion model renders ≤15 s per clip).

Modules: planner (Gemini beat plan) · avatar (H3 lip-synced presenter clips) · compose (frame renderer).
"""
