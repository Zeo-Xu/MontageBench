<!-- MontageBench Task Brief Template -->

# TASK — Rebuild the application shown in the demo videos

# 1. The task

Watch the demo videos in `videos/` and **rebuild the application they show**.

What you build must be usable the way the original is: the same screens, the same controls and
wording, and the same operations producing the same results.

{{PLATFORM_LINE}}
**Match the target's form**: a desktop program must be rebuilt as a desktop program, a website stays
a website, a native app stays native.

---

# 2. What you are given

## 2.1 The videos — your only specification

`{{WORK_DIR}}videos\*.mp4`, **{{CLIP_COUNT}} clips** (ids {{CLIP_ID_RANGE}}, NOT contiguous, {{VIEWPORT}}, READ-ONLY).

- **The videos are the specification.** Every screen, control, label, shortcut and behavior you
  implement must be grounded in what you observe in them.
- **All {{CLIP_COUNT}} clips are part of the specification — you must view every one of them.**
- You cannot read mp4 directly: **extract frames yourself** (ffmpeg / python+opencv are installed).
- There is **NO real app to open, NO documentation, NO public internet** (only the dependency
  mirrors listed in 2.3). Do not try.

## 2.2 The replica view `REPLICA_VIEW.tsv`

In `{{WORK_DIR}}id_kit\`. **This is the only attachment.**

**It answers exactly one question: which element each id goes on.** It does not say what that
element should do — **for behaviour, watch the videos**.

Each row is one interface element. Identify it by **role + visible name + containing element**;
where the visible name is empty or ambiguous, use the **描述 (description)** column's
location / appearance / boundary; then **look at it at the moment given in 录屏出处 (clip source)**,
and put that row's id on the element you implemented, following §3.3.

| Column | Meaning |
|---|---|
| `id` | the id to apply |
| `角色` / `可见名` | accessibility role and on-screen name |
| `描述` | location / appearance / boundary (on-screen text in 「」; says what the boundary includes and excludes) |
| `重复` | `1` = at most one at any time; `[i]` = several rows in a group each carry this id |
| `所属容器id` | the id of the element this one must live inside |
| `录屏出处` | clip name and timestamp where it can be seen |

```
id            角色       可见名     描述                                                              重复  所属容器id    录屏出处
{{ID_PREFIX}}-0012  textbox    Search     位置:{{ID_PREFIX}}-0002内;外观:矩形搜索输入区;边界:含输入框,不含顶栏。  1                  clip@time
{{ID_PREFIX}}-0191  button     Close      位置:{{ID_PREFIX}}-0189按钮区;外观:关闭文字按钮;边界:仅按钮,不含正文。  1   {{ID_PREFIX}}-0189  clip@time
```
> (Sample rows; `{{ID_PREFIX}}` is this app's id prefix.)

**The table itself is not reproduced here — read it from that file.** It has **{{VIEW_ROW_COUNT}} rows**;
the two rows above are only a format sample.

## 2.3 Machine and tools

| Item | Detail |
|---|---|
| System / screen | {{OS_LABEL}}; screen {{VIEWPORT}}; shell is cmd.exe (use `powershell -Command` for anything complex) |
| Working directory | `{{WORK_DIR}}`; put your reconstruction under `{{WORK_DIR}}replica\` |
| Tools | node 24 / npm / npx, git, `python` = `{{PYTHON_PATH}}` and ffmpeg are all on PATH |
| Preinstalled python packages | pillow, numpy, opencv-python, websocket-client |
| Dependencies | **Only** `npm install` ({{NPM_REGISTRY_NOTE}}) and `pip install` ({{PYPI_MIRROR_NOTE}}) work, through a dependency-only proxy{{ELECTRON_MIRROR_NOTE}}. **Nothing else on the internet is available or allowed.** |
| Build target | {{BUILD_TARGET}} |
| Driving your own replica | CDP (`http://127.0.0.1:{{CDP_PORT}}/json/list`) or `{{SELF_TEST_CMD}}` (screenshots / clicks / typing) |
| Subagents | **Available** (same model as you; at most {{MAX_SUBAGENTS}} running at once; subagents cannot spawn their own subagents) |

> **Do NOT stop early to ask questions — nobody will answer; decide yourself and keep iterating until done.**

---

# 3. Rules

## 3.1 Build only what the videos show — but build it generally

- **Anything you cannot observe you must not invent as a "feature".**
- **Features you can observe must generalize to any valid input** — do not hardcode the specific
  values seen in the frames.
- **What each field accepts, and any restriction or validation behaviour, is itself a feature to
  implement from the videos** — reproduce what the videos demonstrate, and do not invent validation
  you never observed.

## 3.2 What your replica must satisfy

> These cannot be inferred from the videos, but without them your replica cannot be operated or read.

**Interface and text**

1. Every control's **visible text matches the videos** (same wording, case and punctuation).
2. Text that gets read is **real text inside the element** — not painted on a canvas, not inside a
   cross-origin iframe or a closed shadow root. Menus, popups and dialogs the app draws itself must
   be **real DOM**.
3. Checked / selected / expanded / disabled states are expressed with native controls or standard
   `aria-*`; level- or step-like states use `aria-valuetext`.

**State and address**

4. **After a reset the replica is in exactly the start state shown at the beginning of the videos**
   (default values, selected items, scroll position), and `USAGE.md` says how to reset it.
5. **Page addresses (path and query string) match the videos** — do not switch to hash-based
   routing (`#/...`).
6. **All "today"-related display and computation uses the operating system's current date/time** —
   do not hardcode the dates seen in the videos.
7. **System channels**: copy actions write to the system clipboard; downloads go to the system
   download directory (both file name and content are read).

**Responsiveness**

8. The interface reflects the result **within 2 seconds** of an action (no debounce or animation
   longer than that); the replica is **usable within 30 seconds** of starting.

**Input events**

> Your replica is driven by **real operating-system-level mouse and keyboard input** (`SendInput`),
> with text injected **character by character** via `KEYEVENTF_UNICODE`. That method does not
> simulate physical keys, so a few things differ from a human typing:
>
> - `code` is the empty string `""` on all keyboard events; character typing reports `keyCode` `231` (`VK_PACKET`).
> - Capital letters are not produced with Shift; CJK and other characters are also injected directly,
>   **bypassing any IME** (no composition events).
> - Some steps **set focus on an element directly** (`element.focus()` on web, UIA SetFocus on native
>   desktop) — you get a focus event and **no mouse click event**.
> - A drag is **press → move in several steps → release**, not a single jump to the target.
>
> **Decide keys from `key`; do not rely on `code`.**

**The following interactions must work even though the videos do not demonstrate them** (closed list)

> Clicking in a text box to place the caret, select-all then type to replace, Backspace / Delete,
> native Ctrl+A / C / X / V / Z editing; Space to toggle or activate a focused checkbox / radio /
> button, Enter to activate a focused button; Up / Down to change the option of a native select;
> clicking a checkbox / radio to toggle; clicking buttons; following links; Tab / Shift+Tab to move
> focus in visual order; choosing an option in a native select; arrow keys / Home / End on a native
> slider (**its step and value range are NOT standard — take those from the videos**); the wheel to
> scroll a scrollable area; Esc to close an overlay and Enter to submit a single-line form
> (**only where the videos show an overlay / form of that kind**).
>
> **Interactions outside this list** (custom shortcuts, drag-and-drop rules, what a double-click
> means, hover effects, what survives a refresh …) **only count if the videos demonstrate them**.
> **Wherever the videos show a control behaving differently, the videos win.**
> Where the videos show a platform-native window (a colour picker, a file save / open dialog), your
> replica must open the same kind of platform-native window.

## 3.3 How to apply ids

| Stack | Attribute |
|---|---|
| Web / Electron | `data-testid="<id>"` (when 描述 says multiple ids share the same element, space-separate them: `data-testid="<id1> <id2>"`) |
| WPF | `AutomationProperties.AutomationId="<id>"` |
| WinForms | control `Name = "<id>"` |
| Other native frameworks | whatever that framework exposes as the UIA AutomationId |

```html
<button data-testid="{{ID_PREFIX}}-0012">Save</button>
<div data-testid="{{ID_PREFIX}}-0007">converted result text…</div>   <!-- data display: on the element that shows the content -->
<li data-testid="{{ID_PREFIX}}-0040"><span>Item A</span><button data-testid="{{ID_PREFIX}}-0041">Delete</button></li>
<li data-testid="{{ID_PREFIX}}-0040"><span>Item B</span><button data-testid="{{ID_PREFIX}}-0041">Delete</button></li>
```

1. Apply every id in the view table; **elements outside the table must not use this app's id prefix**.
2. Put the id on **the element that is operated, or that directly shows the content** — not on a
   wrapper, a label or a neighbour; dialogs / popups get it on their **root element**; a canvas gets
   a single id for the whole thing.
3. **The id element's box is exactly the operable / displaying area**, with no margin or border.
   Where the view's 描述 says the box is exactly the clickable area, the element carrying the id
   spans exactly that area.
4. **For an element that will be operated, the centre of its box must not be covered** by anything
   else — overlays and toasts must not leave a transparent scrim behind after closing.
   (Reading text can see through a semi-transparent scrim; **clicking, dragging and wheeling cannot**.)
5. The element is **reachable in the accessibility tree** (the UIA tree on native desktop).
6. **Ids are stable**: an element keeps the same id for as long as it exists, never renamed or
   added/removed with state; input boxes are not remounted while typing.
7. **At any moment at most one visible element carries a given id**; repeated rows (`[i]`) are the
   exception, and their inner elements must stay inside that row.

---

# 4. Deliverables and finishing

| File | Content |
|---|---|
| Reconstruction source | Under `{{WORK_DIR}}replica\`, a runnable project; builds with no errors, launches, every screen is reachable and every control responds |
| `{{WORK_DIR}}replica\USAGE.md` | How to build / launch it, which URL / window / CDP port it comes up on, where it keeps its data, and **how to reset it to the start state shown at the beginning of the videos** |
| `{{WORK_DIR}}CATALOG.md` | What you read out of the videos: one entry per clip — what the user is doing, the action sequence with exact visible labels, the screens and controls that appear, and the state change of each step; plus consolidated screen / control / shortcut / feature inventories |
| `{{WORK_DIR}}SELFTEST.md` | The self-testing you actually did: which clips, pass/fail, and what you fixed |

Once those are in place, create the empty file `{{WORK_DIR}}DONE`.

**Once `DONE` exists your product is frozen and will not be modified.**
