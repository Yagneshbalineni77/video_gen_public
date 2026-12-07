# Dextora AI Video Engine — API & Prompt Authoring Guide

**For the Dextora Education portal team.** This is the single source of truth for sending a
topic to the video engine and getting back a **god-tier, exam-ready, self-sufficient**
explainer video on the first try. Read it once, keep it open while you write prompts.

The engine is already feature-rich. Your job is **not** to describe art or animation — the
engine owns that. Your job is to send a great **script** + tell it **what to show** and
**which exact text must be perfect**. This guide shows exactly how.

> **Golden rule:** every video must teach the topic **on its own** — concept + intuition +
> logic + exam framing + traps + a worked example. If a student would still need the
> textbook after watching, the prompt was too thin.

---

## 0. TL;DR — the 6 things that decide quality

1. **Send the real `subject`** → it auto-picks a purpose-built visual style (§2). Don't describe the art.
2. **Write the `audio_script` as the 8-beat anatomy** (§4) — short sentences, intuition before formula.
3. **Wrap every exact formula/label in `[[ ]]`** (§5.1) → rendered as a guaranteed-perfect graphic.
4. **Use `{{card: ...}}` to show things side-by-side with labels** (§5.2) → the NCERT "classification" scene.
5. **Keep each narration sentence ≤ ~18 words / ≤ 8 seconds** — one idea per scene, or it overruns.
6. **Pick `language`** (English / Hindi) and set `bilingual:true` for the Hindi belt. Captions are automatic.

Everything else (motion, transitions, captions, mastering, watermark) the engine does for you.

---

## 1. The one endpoint you call

`POST /api/v1/generate`  (auth: header `X-API-Key: <PORTAL_API_KEY>`)

```jsonc
{
  "id": 4821,                      // REQUIRED. Your script id — results are keyed to this.
  "audio_script": "…narration…",  // REQUIRED. The spoken narration (see §4).
  "title": "Newton's Second Law",
  "visual_directions": "…",       // OPTIONAL but recommended. Per-beat on-screen visuals (§5).
  "language": "English",          // "English" or "Hindi"  (see §3)
  "subject": "physics",           // Drives the visual style pack (§2). Send the real subject name.
  "duration_seconds": 60,         // Target length. Engine paces scenes to fit.
  "class_id": 11, "subject_id": 3, "chapter_id": 57,
  "script_type": "VIDEO",
  "bilingual": false              // true → also renders a Hinglish track (2 MP4s, shared visuals)
}
```

**Getting the result** (poll until `status == "done"`):
- `GET /api/v1/videos?ids=4821` → status + URLs
- `GET /api/v1/videos/4821/file`  (add `?lang=hi` for the Hinglish track when `bilingual:true`)
- `GET /api/v1/videos/4821/audio` · `/thumbnail` · `/log` (live progress)

You send **one narration script per topic**; the engine splits it into scenes, generates each
visual (image → animated with motion), pins your `[[ ]]` / `{{card:}}` graphics, adds premium
captions, cross-dissolves the scenes, and assembles the final MP4.

---

## 2. Subjects → visual style packs (pick the right `subject`)

Send the real subject name; it maps to a **purpose-built aesthetic** modelled on the best
educational channels. You do **not** describe the art — just *what to show*.

| `subject` you send | Style pack | Looks like | Best for |
|---|---|---|---|
| `physics`, `computer science` | **physics_intuition** | 3Blue1Brown / MinutePhysics — deep-black stage, glowing vectors/field-lines building one at a time, graphs morphing, high-contrast minimalism | forces, fields, waves, motion, algorithms |
| `mathematics`, `maths` | **physics_intuition** | Same 3B1B school — animated graphs, transformations, visual proofs, glowing geometry | any maths concept |
| `chemistry` | **chemistry_molecular** | 3D molecules with real bond angles, glowing electron clouds, curly-arrow mechanisms, realistic colour-changes | reactions, mechanisms, bonding, trends |
| `biology` | **biology_cinematic** | Kurzgesagt-meets-medical-animation — warm cellular "cities", immersive flythroughs, labelled diagrams | cells, processes, systems, NEET bio |
| `history`, `geography`, `political science`, `economics`, `sociology`, `psychology` | **upsc_infographic** | Vox / CGP Grey / RealLifeLore — animated maps, timelines, cause→effect flowcharts, muted professional palette | UPSC + humanities |
| `english`, `hindi` | ghibli | soft illustrated storytelling | language / literature |

**Premium flat-vector look (`kurzgesagt_vector`)** — a vibrant flat 2D vector motion-graphics
style (Kurzgesagt / TED-Ed): saturated palette, soft glowing shapes, macro depth-of-field,
expensive-looking. Gorgeous for microscopic biology (cells/microbes) and cosmic/big-idea topics.

**Whiteboard teacher look (`whiteboard_doodle`)** — hand-drawn marker-on-board, Numberphile /
MinutePhysics-doodle: a teacher working a problem **step by step**, arrows and highlighter
underlines. Best for **worked examples, derivations, "how to solve" numericals**.

### 2.1 ⭐ Automatic style selection — you usually don't pick at all

You don't have to choose a style. The engine reads your **`subject` + `title` + `audio_script`**
and **auto-selects the best-fit style** from a library of **16** (each modelled on a gold-standard
educational channel). Two layers:

1. **Subject → base style** (the table above).
2. **Topic keywords override it** when a different look clearly suits the topic better.

So the *same subject* intelligently changes look by topic:

| You send | Auto-picked style | Why |
|---|---|---|
| biology · "immune system kills a virus" | `kurzgesagt_vector` | microbes → vibrant vector |
| biology · "the human heart & circulation" | `biology_cinematic` | organs → cinematic-medical |
| physics · "Newton's second law" | `physics_intuition` | mechanics → 3B1B |
| physics · "journey into a black hole" | `kurzgesagt_vector` | cosmic → wonder look |
| maths · "solve this quadratic step by step" | `whiteboard_doodle` | worked example → teacher board |
| maths · "Pythagoras visual proof" | `physics_intuition` | intuition → 3B1B |
| computer science · "how an AI learns" | `neon_cyber` | tech → futuristic |
| history · "fall of the Mughal empire" | `upsc_infographic` | maps/timeline → Vox |

**What this means for you:** just send an honest `subject` and a descriptive `title` /
`audio_script`. The more specific your wording ("microbes", "black hole", "solve step by step",
"human heart"), the more precisely the engine locks the perfect style. To *force* a specific look,
ask the Dextora team to pin it (or say so in `visual_directions`) — but 95% of the time, let it choose.

**Full style library** (16): `physics_intuition` (3B1B), `chemistry_molecular`,
`biology_cinematic`, `kurzgesagt_vector` (Kurzgesagt/TED-Ed), `upsc_infographic` (Vox/CGP Grey),
`whiteboard_doodle` (Numberphile), `neon_cyber` (tech), `academic_science` (3D textbook),
`bold_minimal` (corporate), `ghibli_anime`, `editorial_collage` (paper-cut), `vintage_print`,
plus cinematic photoreal packs (`cinematic_portrait`, `warm_documentary`, `dark_cinematic`,
`cold_thriller`) for narrative/history dramatisation.

---

## 3. Language & captions (automatic, premium)

- `language: "English"` → English narration + **English captions** (Montserrat, voice-synced).
- `language: "Hindi"` → Hindi narration + **Devanagari captions**.
- `bilingual: true` → renders a **second Hinglish track** on the same visuals; its captions are
  rendered in **Devanagari** (spoken Hinglish is transliterated to Hindi script).

Captions are **force-aligned to the actual voice** (word-perfect timing) with a per-word
highlight — you configure nothing. For Hinglish intuition + English exam-vocabulary
code-switching, just write the `audio_script` that way.

---

## 4. How to write the `audio_script` (this is 80% of quality)

Follow the **Universal Video Anatomy**. Short sentences (**≤ 15–18 words**). One idea at a time.
Order the beats:

1. **Hook (first 3s)** — a curiosity gap or stakes, never "Today we'll learn…".
   *"Push an empty cart, it rolls away. Push a loaded truck the same way — it barely moves. Why?"*
2. **Promise** — *"By the end you'll solve any projectile question in 15 seconds."*
3. **Intuition** — a concrete everyday analogy **before** the formal definition (cricket, traffic,
   food, WhatsApp). *Concrete before abstract.*
4. **Core concept** — the formal explanation.
5. **Derivation / logic** — build any equation term-by-term with meaning (never a wall of algebra).
6. **Exam lens** — how it's tested, the common trap, what carries marks.
7. **Worked example** — one problem reasoned aloud (the *decision-making* is the lesson).
8. **Recall hook** — a one-line summary + a vivid **memory trigger** for the exam.

Also weave in: a **misconception → correction** ("you'd think X… actually Y"), one
**active-recall beat** ("what happens if the forces cancel?"), and a warm "we're figuring this
out together" tone.

> The engine's script layer reinforces all of this automatically — but the closer your
> `audio_script` already follows the anatomy, the better the result. **Pace: ~2.5 words/second,
> so a 60s video ≈ 150 words ≈ 8–10 short sentences ≈ 6–8 scenes.**

---

## 5. `visual_directions` — steer each beat (optional, powerful)

Timestamped, one line per beat. The engine turns each into an accurate keyframe, then **animates
it with motion** (never a static slideshow). Describe **what to show and what moves**:

```
0:00-0:06 → an empty cart and a heavy truck side by side on a dark stage, identical push arrows; the cart zooms off, the truck barely creeps
0:06-0:12 → two glowing spheres, one small one large, same force arrow each; small zips away, large drifts slowly
0:12-0:18 → glowing formula [[F = ma]] fades in over a force arrow, mass block and acceleration arrow
0:18-0:26 → a glowing box pushed along a line leaving a motion trail [[a = 10 N ÷ 5 kg = 2 m/s²]]
```

You describe the *content and the motion*; the **subject pack** decides the *look*.

### 5.1 ⭐ Pixel-perfect formulas & labels — the `[[ ]]` marker

**AI image models garble exact text** (they render "F=ma" as "F=a", "CO₂" as "C2", "9" as "16").
So for **any** formula, equation, chemical notation, exact date, or must-be-correct label, wrap
the exact text in **double square brackets**. It is rendered as a **guaranteed-accurate on-screen
graphic** (a clean panel that **fades in**), instead of being drawn by the AI:

```
[[F = ma]]
[[a² + b² = c²]]
[[6CO₂ + 6H₂O → C₆H₁₂O₆ + 6O₂]]
[[c = √25 = 5]]
[[E = mc²]]
[[Article 356]]
```

- Use proper **Unicode**: subscripts ₂ ₃, superscripts ² ³, arrows → ⇌, × ÷ √ ± ° Δ, Greek λ μ π θ.
- Keep each marker **short** (one formula/term). Put it in `visual_directions` **or** inline in
  the `audio_script` — both work.
- **This is your NCERT-exactness lever — use it for EVERY formula.** (Proven: our physics/maths
  flagships render `F = ma`, `a = 10 N ÷ 5 kg = 2 m/s²`, `3² + 4² = 9 + 16 = 25`, `c = √25 = 5`
  perfectly, every time.)

### 5.2 ⭐ Show-each-thing-with-a-label — the `{{card: …}}` marker  *(NEW)*

When you need to **show several items side-by-side, each with its own label underneath** — the
classic NCERT "classification / labelled diagram" scene (three protists, three white blood cells,
types of joints, parts of a leaf) — use a **card**. Each specimen is generated **in isolation,
background-matted clean, and composited with a guaranteed-correct label pill below it** — so the
labels are always spelled and placed perfectly (never AI-garbled).

**Syntax** (put in `visual_directions`, or inline in the `audio_script` at that beat):

```
{{card: <Header> | <specimen description> :: <Label>
                | <specimen description> :: <Label>
                | <specimen description> :: <Label> }}
```

- `Header` = the card title (rendered as a pill at the top).
- Each `… :: Label` = one specimen. The text **before** `::` describes what to draw (be specific
  and visual, **no text in it**); the text **after** `::` is the exact label shown below it.
- **Up to 4 items** per card (they lay out in a clean row).

**Example** (from our biology flagship — renders three isolated, matted immune cells, each
labelled beneath):

```
{{card: White Blood Cells
   | a single neutrophil, multi-lobed purple nucleus, pale granular body :: Neutrophil
   | a single macrophage with reaching pseudopod arms, warm amber body :: Macrophage
   | a single round lymphocyte, large dark blue-purple nucleus, thin cyan rim :: Lymphocyte }}
```

More card ideas: `{{card: Types of Joints | ball-and-socket hip joint :: Ball & Socket | hinge elbow joint :: Hinge | pivot neck joint :: Pivot }}` ·
`{{card: Parts of a Neuron | branching dendrites :: Dendrites | long myelinated axon :: Axon | axon terminals :: Synapse }}`

### 5.3 ⭐⭐ Deterministic "truth" markers — exact science, never hallucinated  *(NEW)*

> **AUTOMATIC (default on):** you usually **don't need to add these yourself.** The engine reads
> every script and **auto-injects** the right truth marker wherever a scene shows an exact object
> (a molecule, reaction, the periodic table, a graph, a circuit, a diagram). Cinematic/analogy
> beats stay full Veo. Add a marker **manually** only when you want to *force* a specific one or
> override the auto choice — the syntax below also lets you be precise.

For anything that must be **structurally exact** — a molecule, a balanced reaction, a graph, a
circuit, a force diagram, the periodic table — a **truth marker** (auto-injected, or written by you
in `visual_directions` / a scene's `image_prompt`) renders it with a **real scientific library**
(RDKit / matplotlib / a built-in periodic table) instead of an AI image, so it is **100% correct and
rock-steady** (no shimmer). AI never draws these.

| Marker | Renders (exactly) | Example |
|---|---|---|
| `{{mol: …}}` | molecule structure(s), labelled | `{{mol: benzene \| CCO :: Ethanol}}` |
| `{{rxn: … >> …}}` | reaction with correct structures + arrow | `{{rxn: HCl + NaOH >> NaCl + H2O}}` |
| `{{mol3d: …}}` | rotating 3D ball-and-stick molecule | `{{mol3d: glucose}}` |
| `{{ptable}}` / `{{ptable: …}}` | full periodic table, optional highlight | `{{ptable: group 17}}` · `{{ptable: Na, Cl}}` |
| `{{graph: …}}` | exact function graph | `{{graph: x**2-3*x-4 ; x=-3..6 ; title=A quadratic}}` |
| `{{fbd: …}}` | free-body / vector diagram | `{{fbd: F@0@0.8 ; friction@180@0.4 ; mg@270@0.7 ; N@90@0.7}}` |
| `{{geo: …}}` | right-triangle geometry | `{{geo: a=3 ; b=4 ; squares}}` |
| `{{circuit: …}}` | circuit schematic | `{{circuit: voltage_divider}}` |

Notes:
- **Molecules:** use a common **name** (benzene, glucose, ethanol, aspirin, NaOH, H2SO4…) or a raw
  **SMILES** (e.g. `CCO`). SMILES always works for exotic molecules. `:: Label` sets the caption.
- **`{{graph}}`:** expressions are Python/sympy math (`x**2`, `sin(x)`, `x/4`). Separate multiple
  curves and options with `;`. Options: `x=min..max`, `title=…`, `xlabel=…`, `ylabel=…`.
- **`{{fbd}}`:** each force is `label@angle@magnitude` (0°=right, 90°=up, magnitude 0–1).
- **Whiteboard style:** add `; whiteboard` to any `graph`/`fbd`/`geo`/`circuit` marker for a
  hand-drawn "teacher at the board" look (still exact).
- Pin the **balanced/exact equation** with `[[ ]]` on the same beat (the marker draws the *picture*,
  `[[ ]]` draws the *equation text*). e.g. `{{rxn: HCl + NaOH >> NaCl + H2O}}` + `[[HCl + NaOH → NaCl + H₂O]]`.

**When to use which marker:**
- One exact **formula / equation / term** as text → **`[[ ]]`** (§5.1).
- **Several objects compared, each labelled** (photos/illustrations) → **`{{card:}}`** (§5.2).
- **Exact science** (molecule / reaction / graph / circuit / diagram / periodic table) → **truth markers** (§5.3).
- **Cinematic / conceptual** (hooks, energy, real-world, "why it matters") → just describe it → **Veo** animates it.

> **The golden combo (SOTA):** cinematic Veo beats for the story + truth markers for the exact
> science + `[[ ]]` for the equations. That's how a chemistry/physics/maths video is both beautiful
> **and** exam-accurate.

---

## 6. Per-subject copy-paste recipes (real, tested)

These are the exact patterns that produced our flagship videos. Adapt the topic; keep the shape.

### Physics / Maths — `subject:"physics"` or `"maths"` (physics_intuition)
Dark 3B1B stage. Build vectors/graphs step-by-step. **Pin every formula with `[[ ]]`.**
```
audio_script: hook (cart vs truck) → intuition (mass = resistance) → concept [[F = ma]]
              → meaning [[a = F / m]] → worked example [[a = 10 N ÷ 5 kg = 2 m/s²]] → recall [[F = ma]]
visual_directions:
  0:12-0:18 → force arrow, mass block, acceleration arrow appear one by one [[F = ma]]
  0:18-0:26 → glowing box pushed along a line with a motion trail [[a = 10 N ÷ 5 kg = 2 m/s²]]
```

### Maths (geometry) — `subject:"maths"` (physics_intuition)
```
0:00-0:06 → a ladder leaning on a wall forms a glowing right triangle, right-angle marked
0:06-0:12 → a coloured square grows outward on each of the 3 sides
0:12-0:18 → the two small squares' areas flow as particles into the big square [[a² + b² = c²]]
0:18-0:25 → triangle with legs 3 and 4 [[3² + 4² = 9 + 16 = 25]]
0:25-0:32 → hypotenuse lights up [[c = √25 = 5]]
```

### Chemistry — `subject:"chemistry"` (chemistry_molecular)
Describe the mechanism; mark the equation.
```
0:04-0:09 → SN2: OH⁻ approaches bromomethane opposite the bromine, electron pair as a cyan cloud
            along a curved arrow, umbrella-flip inversion [[OH⁻ + CH₃Br → CH₃OH + Br⁻]]
```

### Biology — `subject:"biology"` (biology_cinematic)
Cinematic cell scenes + a `{{card:}}` for any "types of / parts of" beat.
```
0:00-0:05 → cinematic bloodstream, a glowing immune cell faces a spiky virus
0:10-0:16 → {{card: White Blood Cells | neutrophil… :: Neutrophil | macrophage… :: Macrophage | lymphocyte… :: Lymphocyte }}
0:20-0:26 → many Y-shaped antibodies clip onto spiky viruses, glowing green tags
```

### UPSC / Humanities — `subject:"history"` (or geography/polity/economics) (upsc_infographic)
Maps, timelines, flowcharts.
```
0:06-0:14 → animated flowchart 'How a Bill becomes an Act', boxes light up in sequence [[Article 111]]
```

---

## 7. Full worked example (copy, change the topic)

```jsonc
{
  "id": 5107,
  "title": "Newton's Second Law",
  "subject": "physics",
  "language": "English",
  "duration_seconds": 55,
  "script_type": "VIDEO",
  "bilingual": true,
  "audio_script": "Push an empty cart, it rolls away. Push a loaded truck the same way — it barely moves. The heavier the object, the harder it is to change its motion. We call that resistance mass. That link has a name. Force equals mass times acceleration. More force means more acceleration. More mass means less. Try it. A ten newton push on a five kilogram box gives two meters per second squared. Heavy resists, force persuades. F equals m a — the rule behind every single motion.",
  "visual_directions": "0:00-0:07 → empty cart and heavy truck on a dark stage, identical push arrows; cart zooms off, truck creeps\n0:07-0:14 → two glowing spheres small vs large, same force arrow; small zips, large drifts\n0:14-0:20 → force arrow, mass block, acceleration arrow appear one by one [[F = ma]]\n0:20-0:28 → force bar grows extending the acceleration arrow; mass bar grows shrinking it [[a = F / m]]\n0:28-0:36 → glowing box pushed along a line with a motion trail [[a = 10 N ÷ 5 kg = 2 m/s²]]\n0:36-0:46 → cart and truck icons orbit a glowing centre, recap [[F = ma]]"
}
```

This returns **two MP4s** (English + Hinglish, shared visuals), each with voice-synced captions,
formula overlays, smooth dissolves and the Dextora watermark.

---

## 8. Do / Don't

**Do**
- Send the **real `subject`** (drives the right aesthetic).
- Wrap **every** exact formula/label in `[[ ]]`; use `{{card:}}` for labelled comparisons.
- Write the `audio_script` as the **8-beat anatomy**; short sentences (≤ 18 words).
- Anchor abstractions to an **everyday analogy first**.
- Keep each sentence to **one idea** so it fits one scene (~6–8s).
- Use `bilingual:true` for Hindi-belt reach.

**Don't**
- Don't ask for a **periodic table**, dense equations, or paragraphs of on-screen text as a
  *drawn* visual — the AI hallucinates them. Use `[[ ]]` for exact text; describe models/diagrams
  for the rest.
- Don't write **40-word sentences** — they overrun a scene and the audio gets time-stretched.
- Don't **restate the art style** in the prompt — the subject pack owns the look.
- Don't put more than **~4 items** in one `{{card:}}` — split into two cards instead.

---

## 9. What happens after you POST (so you can trust it)

`audio_script` → split into scenes → **subject style pack** applied → each scene gets an accurate
keyframe (Imagen) → **animated with motion (Veo)** → your **`[[ ]]` formulas** fade in and
**`{{card:}}` specimens** are matted + labelled → **premium voice-synced captions** in the right
language → scenes **cross-dissolved** (no hard cuts) → mastered audio, watermark → final MP4 stored
under your `id`. Poll `GET /api/v1/videos/{id}` for status and pull the file.

*Accuracy is the brand: for NEET/boards, double-check every fact in `audio_script`, pin every
formula with `[[ ]]`, and label every comparison with `{{card:}}`. One wrong on-screen fact costs
trust.*
