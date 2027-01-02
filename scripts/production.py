#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0

"""One production entry: project, posters, pronunciation, timeline and shared Remotion."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import wave
import zipfile
from pronunciation import prepare, check_listening
from production_design import ROOT, ASSETS, STYLE, font_path, poster
from local_voice import wav_info
SKILL_NAME='vi-say'
OUTRO=json.loads((ASSETS/'outro.json').read_text())
INTRO=json.loads((ASSETS/'intro.json').read_text())
PRESETS=sorted(p.stem for p in (ASSETS/'presets').glob('*.json'))
TEMPLATES=['story',*sorted(p.stem for p in (ASSETS/'examples').glob('*.json'))]
HTML_REVIEW_MODES = ('required', 'skip')


def write_json(path, data):
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


def html_review_mode(override, project_path):
    if override is not None:
        return override
    preferences = ROOT / 'private/production-preferences.json'
    for path in (project_path, preferences if preferences.exists() else None):
        if path is None:
            continue
        doc = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(doc, dict):
            raise ValueError(f'{path}: expected a JSON object')
        if 'html_review' in doc:
            mode = doc['html_review']
            if mode not in HTML_REVIEW_MODES:
                raise ValueError(f'{path}: html_review must be required or skip')
            return mode
    return 'required'


def outro_scene(start, end, anchors):
    """Use measured absolute word starts; no invented/fixed narration timing."""
    if set(anchors) != {item['anchor'] for item in OUTRO['items']}:
        raise ValueError('Provide measured 留言/关注/点赞 word starts')
    return {'kind':'cta','outroId':OUTRO['id'],'start':start,'end':end,
            'title':OUTRO['title'],'subtitle':OUTRO['subtitle'],
            'items':[{**item,'at':anchors[item['anchor']]-start} for item in OUTRO['items']]}


def project(path):
    path=Path(path).resolve();doc=json.loads(path.read_text())
    if doc.get('style_id') != STYLE['id']:
        raise ValueError('Use the installed colorful-dragon-v1 style')
    return path.parent,doc


def init(dest, title, subtitle, label, preset='comic', template='story', prompt_file=None):
    if preset not in PRESETS or template not in TEMPLATES:
        raise ValueError(f'Choose preset {PRESETS} and template {TEMPLATES}')
    from prompt_store import check_text, save_prompt
    if prompt_file is not None:
        brief = Path(prompt_file).read_bytes().decode('utf-8')
        check_text(brief)
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=False)
    if prompt_file is not None:
        save_prompt(dest, brief, tool='制作任务', purpose='本期初始要求')
    doc={'style_id':STYLE['id'],'title':title,'subtitle':subtitle,'series':label,
         'modules':json.loads((ASSETS/'presets'/f'{preset}.json').read_text()),
         'narration':'narration.txt','lexicon':'lexicon.json','font':None,'poster':{'theme':'yellow-comic'},
         'scenes':[
             {'kind':'hero','start':0,'end':4,'title':title,'subtitle':subtitle},
             {'kind':'steps','start':4,'end':9,'title':'把过程讲清楚','subtitle':'示例编排，正式制作须按最终口播重新填写时间',
              'items':[{'text':'看问题','detail':'明确要解决什么','at':.5},{'text':'做演示','detail':'展示真实变化','at':1.5},{'text':'看结果','detail':'用证据说明效果','at':2.5}]},
             {'kind':'cta','start':9,'end':13,'title':OUTRO['title'],'subtitle':OUTRO['subtitle'],
              'outroId':OUTRO['id'],'items':[{**item,'at':at} for item,at in zip(OUTRO['items'],[.4,1.2,2.0])]}]}
    doc['modules']['captions']['keywords']=[title]
    if template!='story':
        example=json.loads((ASSETS/'examples'/f'{template}.json').read_text())
        doc['modules']['captions']['keywords']=example.pop('keywords')
        # A template may require a theme (e.g. comic-only fields); keep the preset's other modules.
        doc['modules'].update(example.pop('modules',{}))
        doc.update(example)
        for scene in doc['scenes']:
            for key in ['image','video']:
                if scene.get(key):
                    relative=Path(scene[key])
                    if relative.is_absolute() or '..' in relative.parts:
                        raise ValueError('Template media needs a safe relative path')
                    source=(ASSETS/'examples'/relative).resolve()
                    if not source.is_relative_to((ASSETS/'examples').resolve()):
                        raise ValueError('Template media must stay within examples')
                    target=dest/relative;target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source,target)
    elif preset=='glass':
        for scene,position,action in zip(doc['scenes'],[[830,735],[1780,830],[1720,815]],['peek','hop','celebrate']):
            scene['effects']=[{'type':'bot','id':'helper','variant':'hexagon','position':position,'size':90,'action':action}]
    write_json(dest/'project.json',doc);write_json(dest/'lexicon.json',{})
    (dest/'narration.txt').write_text(('' if doc['modules'].get('character',{}).get('mode')=='none' else INTRO['narration'])+'\n先看问题，再做演示，最后用证据说明结果。\n\n'+OUTRO['closing']+OUTRO['narration']+'\n')
    print(dest/'project.json')


def covers(base,doc,out):
    out.mkdir(parents=True,exist_ok=False)
    f=font_path(str(base/doc['font']) if doc.get('font') else None)
    records=[]
    for aspect in STYLE['covers']:
        options=copy.deepcopy(doc.get('poster',{}))
        if options.get('visual'):options['visual']=str((base/options['visual']).resolve())
        im,info=poster(doc['title'],doc['subtitle'],doc['series'],aspect,f,options)
        filename='cover-'+aspect.replace(':','x')+'.png';im.save(out/filename)
        records.append({'file':filename,**info})
    write_json(out/'layout.json',{'style_id':STYLE['id'],'font':str(f),'covers':records,'visual_review':'required'})
    return records


def compile_project(base,doc,out,*,audio=None,listening=None,preview=False,html_preview=False):
    """Never invent final audio timing; narration and scene coverage must agree."""
    if not isinstance(doc.get('scenes'),list) or not doc['scenes']:
        raise ValueError('Author scenes from final word timing first')
    if not preview and not doc.get('omit_outro') and doc['scenes'][-1].get('outroId') != OUTRO['id']:
        raise ValueError('Append the shared outro narration and its measured scene; omit_outro is only for an explicit user opt-out')
    text=(base/doc['narration']).read_text()
    plan=prepare(text,json.loads((base/doc['lexicon']).read_text()))
    f=font_path(str(base/doc['font']) if doc.get('font') else str(ASSETS/'fonts/Manrope.ttf') if doc.get('modules',{}).get('background')=='studio' else None)
    record = None
    if preview:
        duration=doc['scenes'][-1]['end']
        if isinstance(duration,bool) or not isinstance(duration,(int,float)) or not 0<duration<=600:
            raise ValueError('Preview duration must be 0..600 seconds')
    else:
        if audio is None or (listening is None and not html_preview):
            raise ValueError('Final render requires --audio and --listening; use --preview only for visibly marked silent studies')
        duration=wav_info(audio)['duration_seconds']
        if listening is not None:
            record=json.loads(Path(listening).read_text())
            result=check_listening(plan,audio,record,Path(listening).resolve().parent)
            if not result['record_validated']:
                raise ValueError('; '.join(result['issues']))
    if abs(doc['scenes'][-1]['end']-duration)>.001:
        raise ValueError('Scene endpoint must match measured final WAV duration; rebind word anchors, never stretch animation or audio')
    caption_input=doc.get('captions',[])
    if isinstance(caption_input,str):caption_input=json.loads((base/caption_input).read_text())
    characters=None
    if isinstance(caption_input,dict):
        # align_captions.py output carries per-character timing of the final WAV for spoken cues.
        characters=caption_input.get('characters');caption_input=caption_input.get('captions')
    from speech_cues import resolve_cues
    scenes=resolve_cues(doc['scenes'],characters)
    timeline={'aspect':'16:9','fps':STYLE['video']['fps'],'duration':duration,
              'audio':'audio.wav','character':'dragon.png','fontFile':'font'+f.suffix,
              'captions':copy.deepcopy(caption_input),'overlays':[],'styleId':STYLE['id'],'cartoonScenes':scenes,
              'visualPreview':preview,'bg':STYLE['palette']['white'],'accent':STYLE['palette']['blue']}
    if doc.get('modules') is not None:timeline['modules']=copy.deepcopy(doc['modules'])
    if 'transitionSeed' in doc:timeline['transitionSeed']=doc['transitionSeed']
    if f.name=='Manrope.ttf':timeline['fontWeightRange']='200 800'
    timeline['series']=doc.get('series','小龙带你看')
    rounded=doc.get('modules',{}).get('character',{}).get('mode')=='rounded'
    if rounded:
        timeline['characterClosed']='dragon-closed.png';timeline['characterNeutral']='dragon-neutral.png'
    if doc.get('mouth_cues') and not (preview and html_preview):
        if preview or not audio:raise ValueError('mouth_cues requires its final audio; silent studies use a closed mouth')
        cues=json.loads((base/doc['mouth_cues']).read_text())
        if cues.get('audio_sha256')!=hashlib.sha256(Path(audio).read_bytes()).hexdigest():
            raise ValueError('mouth_cues must be bound to the exact final audio')
        timeline['mouthCues']=cues['mouthCues'];timeline['mouthCueAudioSha256']=cues['audio_sha256']
    for scene in timeline['cartoonScenes']:
        if scene.get('image') and not scene.get('mediaSize') and any(e.get('type')=='focus' for e in scene.get('effects',[])):
            from PIL import Image,UnidentifiedImageError
            try:
                with Image.open(base/scene['image']) as image:scene['mediaSize']=list(image.size)
            except UnidentifiedImageError:
                raise ValueError('Provide mediaSize for vector demo media with focus effects')
    # Validate before reserving output; the exact renderer contract is authoritative.
    cmd=['node','--input-type=module','-e',
         "import {validate} from "+json.dumps((ROOT/'assets/remotion/render.mjs').as_uri())+";"
         "import {resolveCartoonTransitions} from "+json.dumps((ROOT/'assets/remotion/cartoon-motion.mjs').as_uri())+";"
         "let s='';for await(const c of process.stdin)s+=c;console.log(JSON.stringify(resolveCartoonTransitions(validate(JSON.parse(s)))));"]
    timeline=json.loads(subprocess.run(cmd,input=json.dumps(timeline),text=True,capture_output=True,check=True).stdout)
    # Mechanical gate before any output is reserved: captions, highlights, voiced outro, gaps, posters, theme.
    from preflight import run as preflight_run, enforce
    checked=enforce(preflight_run(doc,timeline,audio,preview=preview,outro=OUTRO))
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/'preflight.json',checked)
    for warning in checked['warnings']:print('preflight warning: '+warning,file=sys.stderr)
    shutil.copyfile(ASSETS/STYLE['character']['file'],out/'dragon.png');shutil.copyfile(f,out/timeline['fontFile'])
    if rounded:
        shutil.copyfile(ASSETS/STYLE['character']['closedFile'],out/'dragon-closed.png')
        shutil.copyfile(ASSETS/'dragon-neutral.png',out/'dragon-neutral.png')
    if preview:
        with wave.open(str(out/'audio.wav'),'wb') as w:
            w.setparams((1,2,48000,0,'NONE','not compressed'))
            remaining=round(duration*48000)
            while remaining:
                n=min(remaining,48000);w.writeframes(b'\0\0'*n);remaining-=n
    else:
        shutil.copy2(audio,out/'audio.wav')
        from speech_motion import analyze
        timeline['speechMotion']=analyze(audio,timeline['fps'])
        timeline['characterClosed']='dragon-closed.png'
        shutil.copyfile(ASSETS/STYLE['character']['closedFile'],out/'dragon-closed.png')
    if record is not None:
        # Carry the exact checked conclusion and its evidence with the timeline.
        # The low-level renderer revalidates these against the staged WAV.
        carried_record=copy.deepcopy(record)
        evidence_source=Path(listening).resolve().parent/record['evidence']['path']
        evidence_name='listening-evidence'+evidence_source.suffix
        shutil.copyfile(evidence_source,out/evidence_name)
        carried_record['evidence']['path']=evidence_name
        write_json(out/'listening.json',carried_record)
        timeline['audioReview']={'pronunciation':'pronunciation.json','listening':'listening.json'}
    # Copy only explicitly authored local screenshots; no synthetic interface claims.
    for i,s in enumerate(timeline['cartoonScenes']):
        for key in ['image','video']:
            if s.get(key):
                src=(base/s[key]).resolve()
                if not src.is_file():raise ValueError('Missing demo media: '+str(src))
                name=f'scene-{i}{src.suffix}';shutil.copy2(src,out/name);s[key]=name
    write_json(out/'timeline.json',timeline);write_json(out/'pronunciation.json',plan)
    (out/'spoken.txt').write_text(plan['spoken_text'])
    if not html_preview:
        covers(base,doc,out/'covers')
    return out/'timeline.json'


def package_skill(output):
    """Ship runtime resources, not developer tests, reports, media outputs or caches."""
    output=Path(output).resolve()
    if output.exists():raise FileExistsError(output)
    # Validate all distributable recipes through the actual effect contract.
    subprocess.run(['node',str(ROOT/'assets/remotion/effects/catalog.mjs'),'--json'],check=True,capture_output=True,text=True)
    files=[ROOT/'SKILL.md',ROOT/'LICENSE',ROOT/'NOTICE']
    excluded={'tests','__pycache__','node_modules','.cache','.remotion'}
    for folder in ['agents','references','scripts','assets']:
        for parent,dirs,names in os.walk(ROOT/folder):
            dirs[:]=[d for d in dirs if d not in excluded]
            for n in names:
                p=Path(parent)/n
                if n.startswith('test_') or n.endswith(('.pyc','.DS_Store')) or n=='.DS_Store':continue
                if p.is_symlink():raise ValueError('Unexpected symlink in distributable: '+str(p))
                files.append(p)
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(files):z.write(p,Path(SKILL_NAME)/p.relative_to(ROOT))
    print(json.dumps({'archive':str(output),'files':len(files),'cache_included':False},ensure_ascii=False))


def main():
    if sys.argv[1:2] in (['revise-delivery'], ['promote-delivery']):
        from revise_delivery import main as revise_main
        return revise_main(sys.argv[2:], promote=sys.argv[1] == 'promote-delivery')
    if sys.argv[1:2] == ['check-delivery']:
        from check_delivery import main as delivery_main
        raise SystemExit(delivery_main(sys.argv[2:]))
    if sys.argv[1:2] == ['check-recorded-edit']:
        from check_recorded_edit import main as edit_main
        raise SystemExit(edit_main(sys.argv[2:]))
    if sys.argv[1:2] == ['render-recorded-edit']:
        from render_recorded_edit import main as render_edit_main
        return render_edit_main(sys.argv[2:])
    if sys.argv[1:2] == ['record-prompt']:
        from prompt_store import main as prompt_main
        return prompt_main(sys.argv[2:])
    if sys.argv[1:2] == ['city-model']:
        from city_model import main as model_main
        return model_main(sys.argv[2:])
    if sys.argv[1:2] == ['city-flicker']:
        from city_flicker import main as flicker_main
        return flicker_main(sys.argv[2:])
    if sys.argv[1:2] == ['archive']:
        from archive_project import main as archive_main
        return archive_main(sys.argv[2:], prog=f'{Path(sys.argv[0]).name} archive')
    ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='command',required=True)
    a = sub.add_parser('city-share', help='Package the selected city HTML edition with its offline media')
    a.add_argument('version', type=Path)
    a.add_argument('--output', type=Path, required=True)
    a = sub.add_parser('organize-city-preview', help='Refresh the latest city preview folders after adding documents')
    a.add_argument('root', type=Path)
    a = sub.add_parser('share-preview-media', help='Consolidate media of existing numbered previews')
    a.add_argument('root', type=Path)
    a = sub.add_parser('publish-preview', help='Publish a finished custom offline HTML preview as the next shared version')
    a.add_argument('ready', type=Path)
    a.add_argument('--city', action='store_true', help='Use city series folders for a custom preview')
    a.add_argument('--custom-layout', action='store_true', help='Preserve an explicitly requested custom HTML layout')
    a.add_argument('--output-dir', type=Path, required=True)
    sub.add_parser('city-flicker', help='Locate possible single-frame flashes for inspection')
    a = sub.add_parser('city-export', help='Export a real-time single-file city HTML to a new MP4')
    a.add_argument('html', type=Path)
    a.add_argument('--output', type=Path, required=True)
    a.add_argument('--start', type=float, default=0, help='First second to include')
    a.add_argument('--end', type=float, help='Stop before this second')
    a = sub.add_parser('city-render', help='Render a baked, numbered city review')
    a.add_argument('version', type=Path)
    a.add_argument('--output-dir', type=Path, required=True)
    a = sub.add_parser('city-verify', help='Compare a finished MP4 to the selected frozen edition, including 3D frames and WAV')
    a.add_argument('version', type=Path)
    a.add_argument('movie', type=Path)
    a = sub.add_parser('city-poster', help='Prepare and record an ImageGen prompt with local landmark references')
    a.add_argument('project', type=Path)
    a.add_argument('brief', type=Path)
    a.add_argument('--ratio', choices=['16x9','4x3','3x4'], required=True)
    a = sub.add_parser('city-supplement', help='Insert sourced school or product details into an existing city script')
    a.add_argument('script', type=Path)
    a.add_argument('additions', type=Path)
    a.add_argument('--output', type=Path, required=True)
    a = sub.add_parser('city-check-script', help='Verify city coverage in the draft before recording')
    a.add_argument('plan', type=Path)
    a.add_argument('draft', type=Path, help='JSON with captions containing id and text')
    sub.add_parser('city-model', help='Generate a street or close-up GLB from reusable building parts')
    a = sub.add_parser('city-quality', help='核对单文件城市片的路线、讲解、区域切换和看样记录')
    a.add_argument('html', type=Path)
    a.add_argument('--report', type=Path, help='新建看样单 JSON')
    a.add_argument('--review', type=Path, help='本版实看实听后填写的看样单')
    a.add_argument('--handoff', action='store_true', help='缺少本版看样记录时返回失败')
    a = sub.add_parser('city-extract-models', help='Recover embedded GLBs and their camera poses from an offline city HTML')
    a.add_argument('html', type=Path)
    a.add_argument('--output-dir', required=True, type=Path)
    from city_start import add_commands
    add_commands(sub)
    a = sub.add_parser('city-plan', help='Create a new full 3D episode with the current coverage, cue and route fields')
    a.add_argument('city')
    a.add_argument('--memory',action='store_true',help='Include an author-supplied memory and a later callback')
    a.add_argument('--series',type=Path,help='本地系列资料目录，复用足迹和全国地图')
    a.add_argument('--voice-only',action='store_true',help='用纯旁白对齐字幕，逐句检查终混里的旁白')
    source = a.add_mutually_exclusive_group()
    source.add_argument('--city-glb',type=Path,help='已和本期地形配准的街区模型，省略时按地形和建筑轮廓生成')
    source.add_argument('--streets',type=Path,help='本地经纬度 GeoJSON，含 highway 道路、building 建筑，点的 name 和整数 stop 可排站。height 用米')
    a.add_argument('--attribution',help='街区和高程的来源及署名，GeoJSON 也可在顶层用 attribution')
    a.add_argument('--dem',type=Path,help='配合 --streets 的高程 JSON，bounds=[西,南,东,北]，gw/gh 列行数，dem 为从西北逐行向南的等距 Web Mercator 米高网格')
    a.add_argument('--origin',nargs=2,type=float,metavar=('X','Z'),help='街区 GLB 中地块西北角的坐标')
    a.add_argument('--output-dir',type=Path,required=True)
    a = sub.add_parser('city-blender',help='Create an editable .blend using the actual saved camera samples')
    a.add_argument('version',type=Path)
    a.add_argument('--output',type=Path,required=True)
    a = sub.add_parser('city-compare', help='Compare synchronized clips in two numbered city reviews')
    a.add_argument('older', type=Path)
    a.add_argument('newer', type=Path)
    a.add_argument('--output', type=Path, required=True)
    selection = a.add_mutually_exclusive_group()
    selection.add_argument('--frames', nargs='+', type=int, help='Use full-film frame numbers, starting at zero')
    selection.add_argument('--pairs', type=Path, help='跨城市同类镜头对照 JSON，按两版时间轴分别选镜头')
    a = sub.add_parser('city-review', help='Build or preflight the synced 3D city episode')
    a.add_argument('plan', type=Path)
    choice=a.add_mutually_exclusive_group(required=True)
    choice.add_argument('--output-dir', type=Path)
    a.add_argument('--bake-video', action='store_true',
                   help='Explicitly bake legacy per-shot video tracks instead of the default realtime 3D HTML')
    choice.add_argument('--check-only',action='store_true',help='Check the current city, timed route, GLBs, script and WAV')
    choice.add_argument('--tour-preview', type=Path, help='Build a standalone interactive WebGL tour before rendering the film')
    choice.add_argument('--cycles-proof', type=Path, help='Render first, middle, last and cue frames of each Cycles shot to a new directory')
    a=sub.add_parser('init');a.add_argument('directory',type=Path);a.add_argument('--title',required=True);a.add_argument('--subtitle',required=True);a.add_argument('--series',default='小龙实战');a.add_argument('--preset',choices=PRESETS,default='comic');a.add_argument('--template',choices=TEMPLATES,default='story')
    a.add_argument('--prompt-file', type=Path, help='Save the original UTF-8 production brief in the new project')
    for name in ['covers','compile','render']:
        a=sub.add_parser(name);a.add_argument('project',type=Path);a.add_argument('--output-dir',required=True,type=Path)
        if name!='covers':
            a.add_argument('--audio',type=Path);a.add_argument('--listening',type=Path);a.add_argument('--preview',action='store_true')
        if name=='render':a.add_argument('--stills',action='store_true')
    for name, text in (('preview-html', 'Build a playable browser preview without encoding video'),
                       ('review', 'HTML preview plus self-check contact sheets and pacing report; run before showing the user')):
        a = sub.add_parser(name, help=text)
        a.add_argument('project', type=Path)
        a.add_argument('--output-dir', required=True, type=Path)
        a.add_argument('--audio', type=Path, help='Use this narration WAV. By default the preview is silent.')
        a.add_argument('--serve', action='store_true', help='Keep a local player open on 127.0.0.1 after the preview is written')
        a.add_argument('--port', type=int, default=8765)
    a = sub.add_parser('review-mode', help='Resolve the HTML review preference for this production')
    a.add_argument('project', type=Path, nargs='?')
    a.add_argument('--html-review', choices=HTML_REVIEW_MODES, help='Override the preference for this run')
    a=sub.add_parser('pack');a.add_argument('output',type=Path)
    sub.add_parser('revise-delivery', help='Clone delivery scope and lock unchanged artifacts; see revise-delivery --help')
    sub.add_parser('promote-delivery', help='Create a full release manifest from a review; see promote-delivery --help')
    sub.add_parser('check-delivery',help='Check exact delivery files, hashes and poster ratios')
    sub.add_parser('check-recorded-edit', help='Check a recorded edit plan and the actual MP4 and bilingual SRT')
    sub.add_parser('render-recorded-edit', help='Export a reviewed recording edit with bilingual subtitles and its outro')
    sub.add_parser('record-prompt', help='Save the exact input in this project before a tool call')
    sub.add_parser('archive',help='Archive deliverables from a reusable manifest; see archive --help')
    a=sub.add_parser('catalog',help='List implemented effects, parameters and validated templates');a.add_argument('--json',action='store_true')
    args=ap.parse_args()
    if args.command == 'city-quality':
        from city_quality import run
        return run(args)
    if args.command == 'city-extract-models':
        from city_extract import extract
        print(json.dumps(extract(args.html, args.output_dir), ensure_ascii=False))
        return
    if args.command == 'city-supplement':
        from city_production import supplement
        supplement(args.script, args.additions, args.output)
        return
    if args.command == 'city-check-script':
        from city_production import check_city_script
        print(json.dumps(check_city_script(args.plan, args.draft), ensure_ascii=False, indent=2))
        return
    if args.command == 'city-share':
        from preview_versions import share_city_version
        print(share_city_version(args.version, args.output))
        return
    if args.command == 'organize-city-preview':
        from preview_versions import organize_city_preview
        organize_city_preview(args.root)
        return
    if args.command == 'share-preview-media':
        from preview_versions import migrate_media
        print(migrate_media(args.root))
        return
    if args.command == 'publish-preview':
        from preview_versions import publish
        city = args.city or (args.ready / 'city-edition.json').is_file()
        print(publish(args.ready, args.output_dir, city=city, require_player=not (city or args.custom_layout)))
        return
    if args.command == 'city-export':
        from city_export import export
        print(export(args.html, args.output, args.start, args.end))
        return
    if args.command == 'city-verify':
        subprocess.run(['node',str(ROOT/'assets/city-story/render-city.mjs'),str(args.version),str(args.movie),'--verify'],check=True)
        return
    if args.command == 'city-render':
        subprocess.run(['node',str(ROOT/'assets/city-story/render-city.mjs'),str(args.version),str(args.output_dir)],check=True)
        return
    if args.command == 'city-poster':
        from city_poster import prepare as city_poster
        print(json.dumps(city_poster(args.project, args.brief, args.ratio), ensure_ascii=False))
        return
    if args.command in ('city-start','city-direct','city-register'):
        from city_start import run
        try:
            print(run(args))
        except (RuntimeError, IndexError, AttributeError) as exc:
            raise ValueError('请核对城市资料、分镜和声音环境 ' + str(exc)) from exc
        return
    if args.command == 'city-plan':
        from city_plan import create
        print(create(args.city,args.output_dir,memory=args.memory,series=args.series,
                     city_glb=args.city_glb,origin=args.origin,dry=args.voice_only,
                     streets=args.streets, attribution=args.attribution,elevation=args.dem))
        return
    if args.command == 'city-compare':
        from city_compare import compare
        print(compare(args.older, args.newer, args.output, args.frames, pairs=args.pairs))
        return
    if args.command == 'city-blender':
        from city_blender import export
        from preview_versions import selected_city_version
        edition = selected_city_version(args.version)
        if args.output.suffix.lower()!='.blend' or args.output.resolve().is_relative_to(edition):
            raise ValueError('请指定冻结版目录以外的新 .blend 文件')
        export(edition,args.output)
        return
    if args.command == 'city-review':
        from city_production import build_review
        result=build_review(args.plan, args.output_dir, check_only=args.check_only,
                            cycles_proof=args.cycles_proof, tour_preview=args.tour_preview,
                            bake_video=args.bake_video)
        print(json.dumps(result,ensure_ascii=False,indent=2) if args.check_only else result)
        return
    if args.command=='catalog':
        return subprocess.run(['node',str(ROOT/'assets/remotion/effects/catalog.mjs')]+(['--json'] if args.json else []),check=True)
    if args.command=='init':return init(args.directory,args.title,args.subtitle,args.series,args.preset,args.template,args.prompt_file)
    if args.command=='pack':return package_skill(args.output)
    if args.command == 'review-mode':
        print(html_review_mode(args.html_review, args.project))
        return
    base,doc=project(args.project);out=args.output_dir.resolve()
    if args.command=='covers':covers(base,doc,out);print(out);return
    if args.command in ('preview-html', 'review'):
        from tempfile import TemporaryDirectory
        renderer = ROOT/'assets/remotion/render.mjs'
        from preview_versions import publish
        with TemporaryDirectory(prefix='vi-say-preview-') as temp:
            ready = Path(temp) / 'review'
            timeline = compile_project(base, doc, Path(temp) / 'stage',
                                       audio=args.audio, preview=args.audio is None, html_preview=True)
            subprocess.run(['node', str(renderer), str(timeline), str(ready), '--html-preview'], check=True,
                           env={**os.environ, 'VI_SAY_PREVIEW_STAGING':'1'})
            if args.command == 'review':
                from review_pack import build
                report = build(timeline, ready, renderer)
                for finding in report['findings']:
                    print(f'self-check [{finding["check"]}] {finding["message"]}', file=sys.stderr)
            out = publish(ready, out).parent
            print(out/'index.html')
            if args.command == 'review':
                print(out/'self-check/scenes.jpg')
                print(out/'self-check/transitions.jpg')
        if args.serve:
            if not 0 <= args.port <= 65535:
                raise ValueError('--port must be 0–65535')
            subprocess.run(['node', str(ROOT/'assets/remotion/preview-server.mjs'), str(out), str(args.port)], check=True)
        return
    timeline=compile_project(base,doc,out,audio=args.audio,listening=args.listening,preview=args.preview)
    if args.command=='render':
        cmd=['node',str(ROOT/'assets/remotion/render.mjs'),str(timeline),str(out/'video.mp4')]
        if args.stills:cmd+=['--stills',str(out/'stills')]
        subprocess.run(cmd,check=True)
        if not args.preview:
            print('完整自媒体交付请继续执行 check-delivery 正式清单 --handoff，核对发布文案和配套文件。', file=sys.stderr)
    print(timeline)


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError,TypeError,zipfile.BadZipFile,subprocess.CalledProcessError) as error:
        print(str(error),file=sys.stderr);raise SystemExit(1)
