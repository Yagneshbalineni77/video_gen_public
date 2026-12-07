Here is a comprehensive, reverse-engineered catalogue of the on-screen graphic components used in the documentary. This is structured to help an engineer build a modular graphics package (e.g., in HTML/CSS/JS for a web-based renderer, or as After Effects MOGRTs).

### GLOBAL EDITORIAL & DESIGN RULES
*   **Localization:** The audio narration is in Hindi, but **100% of the on-screen typography is in English**.
*   **Background Alternation:** The video alternates between a "Studio Canvas" and "Cinematic Full-Bleed" shots. The ratio is approximately 60% Canvas to 40% Cinematic.
    *   *Studio Canvas:* A pale, cool-grey/blue gradient (approx. `#E8EDF2` in the center radiating to `#D0D8E0` at the edges). It features a very faint, almost imperceptible grid or paper texture.
    *   *Cinematic Full-Bleed:* Archival photos or stock video scaled to 1920x1080. These often feature a heavy dark vignette (opacity 40-60% at edges) to ensure any overlaid white text remains legible.
*   **Corner Logo:** A persistent channel logo sits in the top-right corner.
    *   *Layout:* Approx 120x120px, offset 40px from top and 40px from right.
    *   *Animation:* Fades in at the start, remains static, fades out during full-screen archival commercials.

---

### COMPONENT CATALOGUE

#### 1. Framed Photo
*   **Examples:** 0:17, 1:11, 2:29 (Appears 30+ times)
*   **Layout:** Can be centered or offset to the right/left to balance text. Sizes vary based on asset aspect ratio, but typically occupy 50-60% of the screen (e.g., 1000x800px).
*   **Styling:** Thick solid white border (approx 15px). Heavy, soft drop shadow (`rgba(0,0,0,0.3)`, blur 40px, offset Y 20px).
*   **Animation:**
    *   *Entrance:* Quick fade-in combined with a slight scale-up (95% to 100%) over 0.4s. Easing: Ease-out.
    *   *Hold:* Continuous, very slow scale-up (100% to 105%) over the duration of the clip (usually 3-6 seconds).
    *   *Exit:* Hard cut or quick fade out (0.2s).
*   **Editorial Rule:** The primary vehicle for showing archival imagery, product shots, or portraits without breaking the "Studio Canvas" environment.

#### 2. Person Name / Title Card
*   **Examples:** 1:07, 2:01, 3:20 (Appears ~15 times)
*   **Layout:** Usually positioned middle-left or bottom-left, adjacent to or slightly overlapping a Framed Photo.
*   **Styling:** Features a vertical accent line on the left edge (approx 4px wide, 80px tall, color: `#1A365D`).
*   **Typography:**
    *   *Name:* Serif (similar to Playfair Display or PT Serif), Bold, Title Case, approx 48px, color `#1A365D`.
    *   *Title/Context:* Sans-serif (similar to Montserrat or Roboto), Medium, All-Caps, approx 18px, color `#4A5568`. Spacing: 2px letter-spacing.
*   **Animation:**
    *   *Entrance:* The vertical line draws in (scale Y 0 to 100%). The text wipes in from left to right (masked by the line) over 0.5s.
    *   *Exit:* Wipes back to the left or fades out.
*   **Editorial Rule:** Used exclusively to identify individuals (founders, actors, lawyers) when their portrait is on screen.

#### 3. Split-Screen Pair
*   **Examples:** 0:08, 3:32, 7:49 (Appears ~5 times)
*   **Layout:** Two Framed Photos (usually portraits) placed side-by-side, taking up roughly 80% of the screen width.
*   **Styling:** In the exact dead-center of the screen, overlapping the inner borders of both photos, is a dark blue circle (`#1A365D`, approx 60x60px) containing a white "&" symbol (Serif, 30px).
*   **Animation:**
    *   *Entrance:* The left photo slides slightly right; the right photo slides slightly left. The central "&" badge pops in (scale 0% to 100% with a slight overshoot/bounce) over 0.4s.
*   **Editorial Rule:** Used to establish a relationship, rivalry, or comparison between two key figures or brands.

#### 4. Year / Big Number Card
*   **Examples:** 1:29, 2:15, 4:54 (Appears ~10 times)
*   **Layout:** Dead center on the Studio Canvas.
*   **Typography:**
    *   *Main Number:* Serif, Bold, massive (approx 160px), color `#1A365D`.
    *   *Context Text:* Sans-serif, Medium, All-Caps, approx 22px, color `#4A5568`. Placed directly above or below the number, separated by a thin horizontal line (1px, 50px wide).
    *   *Background Element:* Often features a giant, ultra-faded version of the number (opacity ~5%) acting as a watermark behind the main text.
*   **Animation:**
    *   *Entrance:* Fades in while scaling down (110% to 100%) over 0.6s. Ease-out.
*   **Editorial Rule:** Used as a chapter marker to signify a jump in the timeline or to introduce a new era.

#### 5. Chapter / Section Title Card
*   **Examples:** 2:34, 8:25, 11:32 (Appears ~5 times)
*   **Layout:** Centered on the Studio Canvas.
*   **Typography:**
    *   *Main Title:* Serif, Bold, Title Case, approx 80px, color `#1A365D`.
    *   *Subtitle/Context:* Sans-serif, Medium, All-Caps, approx 20px, color `#4A5568`, placed above the main title.
*   **Animation:** Fades in and drifts upward by about 20px over 0.8s.
*   **Editorial Rule:** Used to introduce a new narrative concept (e.g., "The Advertisement", "The Money Trail").

#### 6. Quote Card
*   **Examples:** 3:56, 7:21, 11:09 (Appears ~5 times)
*   **Layout:** Centered on the Studio Canvas.
*   **Typography:**
    *   *Quote Icon:* A large, stylized opening quotation mark (" ") sits above the text, color `#A0AEC0`, approx 80px.
    *   *Quote Text:* Serif, Bold, Sentence Case, approx 48px, color `#1A365D`.
    *   *Attribution:* Sans-serif, Medium, All-Caps, approx 18px, color `#4A5568`, placed below the quote.
*   **Animation:** Quote icon fades in first. Text fades in line-by-line (or wipes up from a mask) over 0.6s.
*   **Editorial Rule:** Used to highlight a direct statement from a person, a legal document, or a news report.

#### 7. Kinetic Financial Number
*   **Examples:** 0:35, 5:38, 8:48, 9:59 (Appears ~15 times)
*   **Layout:** Centered on the Studio Canvas.
*   **Typography:**
    *   *Number:* Sans-serif or Serif, Bold, approx 130px, color `#1A365D`. Includes currency symbols (₹) and unit abbreviations (Cr).
    *   *Context:* Sans-serif, All-Caps, approx 20px, color `#4A5568`, below a thin separator line.
*   **Animation:** The number acts as a counter, rapidly ticking up from 0 to the target value over 1 to 1.5 seconds. Easing: Ease-out (starts fast, slows down as it hits the final number).
*   **Editorial Rule:** Used to dramatize massive financial figures, debts, or valuations.

#### 8. Process Diagram (Flowchart)
*   **Examples:** 5:10, 9:30, 10:15 (Appears ~4 times)
*   **Layout:** Horizontal alignment across the center of the screen. Usually 3 nodes.
*   **Styling:** Nodes are simple vector icons inside circles. Nodes are connected by a horizontal dotted line (`#4A5568`, 2px stroke).
*   **Typography:** Text below each node: Sans-serif, All-Caps, approx 16px, color `#1A365D`.
*   **Animation:** Sequential entrance. Node 1 pops in -> Dotted line draws to Node 2 -> Node 2 pops in -> Dotted line draws to Node 3 -> Node 3 pops in. Total duration approx 1.5s.
*   **Editorial Rule:** Used to visually explain complex business mechanisms (e.g., how export credit works, how money is laundered through shell companies).

#### 9. Bar / Line Chart
*   **Examples:** 5:52, 11:49, 20:13 (Appears ~4 times)
*   **Layout:** Centered on canvas, occupying roughly 600x400px.
*   **Styling:**
    *   *Bars:* Solid blue (`#2B6CB0`).
    *   *Line Overlay:* Dark line (`#1A365D`, 3px stroke) with circular dots at data points.
*   **Typography:** Axes labels in Sans-serif, approx 16px.
*   **Animation:** Bars scale Y from 0 to 100% sequentially (left to right). The line graph draws itself from left to right. Duration: 1s.
*   **Editorial Rule:** Used to show financial growth over time (e.g., dividend payouts, company sales).

#### 10. Caption Chip
*   **Examples:** 2:21, 9:39, 12:29 (Appears ~10 times)
*   **Layout:** A small rectangular box, usually pinned to the bottom-center or bottom-left of the screen.
*   **Styling:** Solid dark blue background (`#1A365D`). Padding approx 10px 20px.
*   **Typography:** Sans-serif, Bold, Title Case, approx 22px, color `#FFFFFF`.
*   **Animation:** Fades in and slides up 10px over 0.3s.
*   **Editorial Rule:** Used over Full-Bleed Cinematic clips to identify a location (e.g., "Mall Road, Kanpur"), a specific document, or a generic concept (e.g., "Alleged shell firms").

#### 11. Map
*   **Examples:** 1:04 (Appears 1 time)
*   **Layout:** Full screen.
*   **Styling:** Satellite imagery background. A blue circular pin drops on a specific location.
*   **Typography:** City Name (Serif, ~60px, White with drop shadow), Country (Sans-serif, ~24px, White).
*   **Animation:** Map slowly scales up (zooms in). Pin drops from above (scale and Y-position transform). Text fades in.
*   **Editorial Rule:** Establishes the geographical setting of the story.

#### 12. Full-Bleed Cinematic Clip (B-Roll)
*   **Examples:** 0:01, 4:04, 10:03 (Appears constantly)
*   **Layout:** 1920x1080.
*   **Camera Motion:** If the asset is a static photo, it is given a slow, continuous "Ken Burns" effect (pan and zoom, approx 110% to 120% scale over 5 seconds).
*   **Editorial Rule:** Used to break up the graphic-heavy Canvas sections, providing visual pacing, mood, and real-world context.