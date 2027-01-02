# vi-say

[简体中文](README.md) | English

**Explain it with visuals and voice.**

`vi-say` combines **Visual + Say**. It is an Agent Skill for AI coding assistants that turns GitHub projects, websites, articles, recorded footage, and knowledge topics into explainer videos, with matching posters and publishing copy.

The bundled 3D-style cartoon dragon is an example visual style. Characters, colors, voices, posters, and animations can be customized separately. The agent entry point is [SKILL.md](SKILL.md); invoke the skill as `$vi-say`.

The workflow references and example posters are currently written in Chinese. State the desired narration language in your request; the local speech command defaults to Chinese.

## Examples

For complete videos, search for the creator account **ABCD伐木雷** on social media platforms.

| Pet-system walkthrough | Handy tool introduction |
|:---:|:---:|
| <img src="docs/examples/pet-system/poster-3x4.png" alt="Pet-system walkthrough poster: Claude Code connects to GPT, an impeccable case study" width="320"> | <img src="docs/examples/handy/poster-3x4.png" alt="Handy introduction poster: write by speaking" width="320"> |
| [3:4 original](docs/examples/pet-system/poster-3x4.png) · [4:3 original](docs/examples/pet-system/poster-4x3.png) · [Wide original](docs/examples/pet-system/poster-wide.png) | [3:4 original](docs/examples/handy/poster-3x4.png) · [4:3 original](docs/examples/handy/poster-4x3.png) · [Wide original](docs/examples/handy/poster-wide.png) |

## Install and use

### 1. Install the skill

Clone or download this repository, then enter its root directory containing `SKILL.md`. For a first local installation in Codex, create a user-level symbolic link so source changes are available through the installed skill:

```sh
mkdir -p "$HOME/.agents/skills"
ln -s "$PWD" "$HOME/.agents/skills/vi-say"
```

If a skill with that name already exists, update the existing installation instead of creating another link inside it.

You can also copy the complete skill directory to `~/.agents/skills/vi-say/`. A `vi-say.skill` distribution is a ZIP archive: extract its `vi-say/` directory into your agent's skill directory. Keep `SKILL.md`, `LICENSE`, `references/`, `scripts/`, and `assets/` together.

Codex also supports project-level skills under `.agents/skills/vi-say/`. See the [official skill documentation](https://learn.chatgpt.com/docs/build-skills) for discovery locations, symbolic links, and explicit invocation. For other agents, use their supported installation locations and invocation methods; this repository has not been verified individually with every agent.

### 2. Invoke `$vi-say`

Open your production project and describe the task to your agent. Include `$vi-say` to explicitly select this skill. In the Codex CLI or IDE extension, use `/skills` or type `$` to find it. Restart Codex if a new installation has not been discovered.

Copy this template and replace the bracketed values:

```text
Use $vi-say to turn [project URL / website / article / topic / local video path]
into an explainer video for [audience], focused on [one problem or benefit].
Target duration: [duration]. Aspect ratio: [ratio]. Narration language: [language].
Audio: [preserve the recording / use an authorized local voice].
Show the narrated HTML preview first. After approval, render the full MP4
and prepare the posters and publishing copy.
```

Provide the information you already have. The bundled style supplies defaults, so you do not need to fill in every configuration field manually. To review the direction before production, add: **"Only create the poster and outline first. Wait for my confirmation before making the video."**

### 3. Choose a video type

| Video type | Example request |
|---|---|
| [Recorded video](references/routes/recorded.md) | Use $vi-say to edit [recording path]. Keep the original voice and continuous screen actions. Remove filler words and highlight key steps. |
| [City story](references/routes/city-story.md) | Use $vi-say to introduce [city]. The [city workflow](references/tools/city-start.md) starts from a name and builds a narrated 3D tour with a district selector. [Plan a walk and check each stop](references/tools/city-quality.md) without a previous film. Automatic map lookup covers supported Chinese cities. |
| [GitHub project](references/routes/github.md) | Use $vi-say to introduce [repository URL] to developers. Show the real interface and explain who benefits. |
| [Product demonstration](references/routes/product.md) | Use $vi-say to show how to complete [task] in [product], including the entry point and result. |
| [Promotional video](references/routes/promotional.md) | Use $vi-say to create a 30-second homepage loop for [brand] with no narration. Make the message clear with sound off. |
| [Podcast highlights](references/routes/podcast.md) | Use $vi-say to summarize [interview]. Narrate the highlights over muted excerpts and credit the original program. |
| [Article or report](references/routes/article.md) | Use $vi-say to explain [article URL]. Preserve the evidence, conditions, and sources behind each conclusion. |
| [Knowledge explainer](references/routes/knowledge.md) | Use $vi-say to explain [topic] to beginners through examples, diagrams, and state changes. |
| [Case study](references/routes/case-study.md) | Use $vi-say to explain [project]. Use [source files] to show what changed and the key decisions behind the result. |

Choose the video type by the intended outcome. A GitHub introduction can include a demo. To edit a recording of the same project while preserving its audio, start with recorded video. For a single change, go straight to the [shared tasks](SKILL.md#公共能力).

### 4. Prepare capabilities and iterate

The agent checks the environment needed for the task. Editing and rendering require Python, Node/npm, FFmpeg, suitable fonts, and the corresponding dependencies. Voice cloning requires a local model and an authorized recording. See [local speech setup](references/tools/local-tts.md). Store voice samples, accurate transcripts, and configuration in the production project's `private/voice/`. Private voice assets are not bundled with the public skill. You can request a silent preview while speech prerequisites are being prepared.

During initial setup or when you first need narration, the agent checks for an existing voice profile. If none exists, it asks [how to generate narration](references/tools/local-tts.md#首次选择配音模型). **NeuTTS Mini 1** is preselected (about 128 MB with voice cloning). You can also choose **Qwen3-TTS** (about 2.33 GB on Apple silicon or 2.51 GB on Linux x86_64 CPU) or **Use the system default voice without downloading**. System speech requires no recording or voice cloning. The agent reuses existing settings and skips setup for silent projects or edits that keep the original audio.

The selected model goes into **the current production project's `private/models/`**. You can reuse shared weights through a relative configuration path or a project-local symbolic link. Installing or removing the skill does not automatically download or delete models.

Keep authorized voice profiles in separate directories such as `private/voice/female/` and `private/voice/male/`. Choose a profile explicitly or randomly once per episode. Narration, revisions, and the outro reuse that selection; see [voice selection](references/tools/local-tts.md#多音色与每期选择).

Final posters normally use the image-generation tool available to your agent. Script-generated covers are optional layout drafts. Source links require browser or connector access, and local files must be accessible to the agent.

After reviewing a poster or preview, you can ask for a different headline, revised narration, a flowchart, or a new transition. Keep episode-specific requests in the task conversation. For lasting defaults, edit the relevant [workflow stage](references/common/workflow.md); for new behavior, follow the [extension guide](references/extensions.md).

## Shared production workflow

**Understand the material → write the script and storyboard → edit or generate the audio → build the timeline and visuals → review the HTML preview → render and prepare publishing materials after approval.**

New full-length videos default to a browser preview with the video, narration, and captions in sync. After the user approves that version, render the full MP4 and prepare the requested posters and publishing copy. Create a ZIP only on explicit request. To render directly, ask to skip HTML for the episode or set a lasting preference with `html_review`. [HTML review settings](references/common/workflow.md#html-前审)

Use the relevant parts of the [shared workflow](references/common/workflow.md). For videos without narration, time shots to the visuals or music. When [archiving](references/common/archiving.md), keep the video unless the same version has a complete, verified offline HTML preview.

| Stage | Expected result |
|---|---|
| Understand and distill | Audience, one core problem, concrete benefit, and supporting material |
| Script and storyboard | Complete narration or original-audio ranges, with the objects, actions, and results to show |
| Audio | An edited original recording, or local narration checked for terminology and listening quality |
| Timeline and visuals | Captions, characters, flowcharts, demonstrations, emphasis, and transitions timed to the final audio |
| HTML review | Verify layouts, motion, transitions, and audio against the episode timeline |
| Delivery | Video, audio, required captions, posters in three aspect ratios, publishing copy, and actual review records |

When HTML review is skipped, a representative poster can help establish the direction early. Explicit requests for a poster first or a standalone poster set their own order. Generate each required ratio once by default, reuse suitable existing posters, and check them against the video before delivery. For targeted revisions, keep the established typography and material references. [Poster guidelines](references/common/poster.md)

Generated narration uses complete-sentence samples covering every term, then full-track listening for pronunciation, fluency, and voice consistency. Formal audible cartoon output validates that record against the current files; unreviewed audio requires an explicitly named candidate with machine-readable review status. Production and review labels appear in the picture only when explicitly requested with `--show-review-badge`. See the [voice workflow](references/common/voice.md) and [render gate](references/tools/production.md#底层有声小龙门禁).

## Shared capabilities

| Capability | Current implementation or workflow |
|---|---|
| Content and scripts | Agent-led research, topic selection, narration, storyboarding, and source checks |
| Language and voice | Original audio, authorized local voice references, language settings, terminology, pauses, and loudness processing |
| Captions and timing | Timestamp input, caption alignment, emphasis, SRT, and caption post-processing |
| Characters and visuals | Dragon artwork, left/right placement, mirroring, audio-volume-driven mouth movement, colors, and fonts |
| Diagrams and demonstrations | Steps, comparisons, flow relationships, bar charts, screenshots, recordings, and state changes |
| Animation and transitions | Default comic-brick theme with fixed layouts, motion and a comic transition pool; breathing cue cards, spotlight, hand-drawn circles, typewriter, stamp and checklist, timed by spoken words |
| [Promo motion](references/tools/promo-motion.md) | Animated 3D handheld, coin and cursor, pixel fireworks, orbiting icons, spring-loaded keys, rotary dial, scrolling cards and pop-up counters. Customize assets and timing for landscape or portrait silent HTML previews. |
| Consistent outro | Comment → follow → like, with the same voice and measured word timings |
| Posters | Image-generation guidance and separate compositions for three aspect ratios |
| Publishing copy | Episode title, body, relevant links, engagement prompts, and hashtags |
| Review and delivery | Timing and structure checks, evidence and hashes, visual review, audio revision records, and packaging |

`production.py` integrates the default character scenes, asset preparation, mouth analysis, cover drafts, and Remotion rendering. Narration, recording edits, captions, and specialized animation use separate entry points. A single render command does not automatically perform research, writing, narration, and every review step.

## Script commands for development

For everyday use, give the agent a task using the examples above. Run these commands from the repository root when developing or debugging a production project.

```sh
python scripts/production.py init work/demo --title 'Make ideas move' --subtitle 'Characters, rhythm, and color'
```

When using HTML review, wait for approval before creating posters. Follow the [poster guidelines](references/common/poster.md). For an optional code-composed cover draft:

```sh
python scripts/production.py covers work/demo/project.json --output-dir outputs/demo-covers
```

Fill in `narration.txt`, the terminology table, and the scenes. The initial scenes are timing examples for a silent preview; final scenes must be retimed to the actual audio:

```sh
python scripts/production.py render work/demo/project.json --output-dir outputs/demo-preview --preview
```

Final rendering requires the final WAV and a genuine listening-review record. See the [production interface](references/tools/production.md):

```sh
python scripts/production.py render work/demo/project.json --output-dir outputs/demo-final --audio work/demo/final.wav --listening work/demo/REVIEW.json
```

Python requires Pillow; mouth analysis and some graphics tools also need NumPy. Audio/video operations require FFmpeg; some scripts can use `imageio-ffmpeg`. Remotion requires Node/npm and a compatible browser. Use appropriately licensed fonts with the glyphs your content needs; set `VIDEO_FONT_BOLD` when necessary. Speech dependencies, models, and reference voices have a separate [setup guide](references/tools/local-tts.md).

Remotion dependencies are cached in `.cache/remotion/` by lockfile, architecture, and Node major version for reuse across projects.

## Repository structure and customization

```text
SKILL.md                    Task routing, delivery principles, version, and license
LICENSE                     Full Apache-2.0 license text
NOTICE                      Anthony Li copyright and attribution notice
references/routes/          One guide per video type
references/common/          Shared workflow, production tasks, delivery, and archiving
references/extensions.md    Configuration, animation, and scene extension points
references/tools/           Speech, editing, rendering, and repair interfaces
references/styles/          Replaceable character and color guidance
references/runtime/         CPU dependency versions and model provenance
scripts/                    Production, narration, editing, captions, and checks
scripts/tests/              Python regression tests; excluded from skill bundles
assets/production/          Default artwork, colors, motion settings, and outro
assets/remotion/            Scenes, diagrams, transitions, and rendering
assets/shared-motion/       Shared elements and spatial transitions
assets/editorial-motion/    Six editorial layouts and silent examples
assets/anatomy-video/       Time-driven SVG explainer rendering
```

### Script responsibilities

| Purpose | Scripts |
|---|---|
| Default production, cover drafts, and mouth movement | `production.py`, `production_design.py`, `speech_motion.py` |
| Voice selection, local speech, tempo, and terminology | `select_voice.py`, `local_voice.py`, `local_voice_segments.py`, `run_cpu_voice.sh`, `audio_timing.py`, `pronunciation.py` |
| Recording edits and captions | `prepare_recording.py`, `align_captions.py`, `render_captions.py` |
| Simple image-timeline video | `render_video.py` |
| Motion/spatial plans, visual changes, and delivery records | `audit_motion.py`, `scan_visual_holds.py`, `check_spatial_plan.py`, `check_visual_plan.py`, `check_acceptance.py` |
| Audio revision records, energy changes, and noise-reduction evidence | `audio_acceptance_candidate.py`, `audio_revision_audit.py`, `check_audio_energy_regression.py`, `check_background_utility.py` |

Run the [acceptance regressions](scripts/tests/acceptance_regressions.py) for recordings, audio, subtitles, city routes, preview sharing, delivery and archiving. Each check reports its result. For each fix, add a minimal reproduction and a passing control to the relevant test module. Include any new module in the suite.

```sh
python -m unittest -v -b scripts.tests.acceptance_regressions
```

The full Python suite also exercises integrations such as city film rendering.

```sh
python -m unittest discover -s scripts/tests -p 'test_*.py'
```

### Replace individual parts

| What to change | Where to start |
|---|---|
| Colors | [Color guidance](references/styles/colors.md), `style.json.palette` |
| Poster style | [Poster stage](references/common/poster.md), `style.json.poster`, and reference images |
| Voice and language | [Local speech](references/tools/local-tts.md) and the production project's private voice configuration |
| Character and mouth movement | [Character guidance](references/styles/character.md), character artwork, `src/cartoon.jsx` |
| Comic-theme motion and transition pool | `assets/remotion/effects/comic-motion.mjs` |
| Other themes' motion timing and transition pool | `style.json.motion` |
| New or replacement transitions | `cartoon-transitions.mjs`, called through `cartoon-motion.mjs` |
| New diagrams or scenes | The relevant JSX/Python/SVG implementation and input validation; see [extensions](references/extensions.md) |
| Outro | `assets/production/outro.json`, retimed to the actual narration in each episode |
| Publishing copy | [Writing from evidence and formatting the post](references/common/publishing-copy.md) |
| Project archiving | [File selection, verification, and recovery](references/tools/archiving.md) |

Keep type-specific guidance in `references/routes/`. Link each new type from [SKILL.md](SKILL.md). Change shared steps in `references/common/` and document command options in `references/tools/`. Follow the [extension guide](references/extensions.md) to implement and test new behavior. Keep individual project choices in the production project.

## Current scope

- The default dragon and complete Remotion editorial scenes support 16:9 video. Posters have separate 4:3, 3:4, and 16:9 compositions. Vertical character video needs its own layout implementation.
- The character uses transparent image layers with a 3D-style appearance. Mouth opening follows audio volume; this is not a 3D rig or phoneme-based lip sync.
- Local narration supports the default speech reader, NeuTTS Mini 1, and Qwen3-TTS (MLX or PyTorch CPU). Captions require external ASR/alignment results; there is no unified ASR installation and conversion entry point yet.
- The default speech language is Chinese. Specify English or another desired language and test it with your chosen model and voice before producing the full narration. Bundled example text also needs to be adapted to that language.
- Automated checks validate structure, timing, records, and artifact identity. Visual quality and listening still require actual review. Specialized rendering routes are not all integrated into the default production command.

## Versioning and distribution

The single version source is `metadata.version` in [SKILL.md](SKILL.md), using the [Agent Skills metadata field](https://agentskills.io/specification#metadata-field). Development versions use a `-dev` suffix. For a release, update the version without that suffix and create the corresponding Git tag. The existing `0.0.1` tag preserves the earlier main-branch baseline.

```sh
python scripts/production.py pack outputs/vi-say/vi-say.skill
```

A `.skill` file is a ZIP archive whose top-level directory is `vi-say`. Its `SKILL.md` carries the same version. The package includes the Apache-2.0 `LICENSE`, the attribution `NOTICE`, runtime instructions, scripts, and assets while excluding tests, caches, working directories, outputs, and private material.

Editing this repository does not update separately copied skill installations. The repository is [anthonyli/vi-say](https://github.com/anthonyli/vi-say); the skill name and invocation are `vi-say` and `$vi-say`.

## License

The original code and skill documentation in this repository are licensed under the [Apache License 2.0](LICENSE). The author is **Anthony Li**; copyright and attribution are recorded in [NOTICE](NOTICE). Source files use `SPDX-License-Identifier: Apache-2.0`. Redistribution must comply with Section 4 of the license, including providing the license, retaining applicable copyright and attribution notices, and identifying changes in modified files.

Character-generation provenance is recorded in `assets/production/character.json`. Third-party dependencies, reference materials, fonts, and voices retain their respective licenses, regardless of this repository's license change. Private voices, models, fonts, credentials, and dependency caches are not distributed with the skill.
