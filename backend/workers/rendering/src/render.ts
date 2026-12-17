import {createHash,randomUUID} from "node:crypto";
import {createReadStream} from "node:fs";
import {copyFile,mkdir,mkdtemp,rename,rm,stat} from "node:fs/promises";
import {tmpdir} from "node:os";
import {dirname,extname,resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {bundle} from "@remotion/bundler";
import {makeCancelSignal,renderMedia,renderStill,selectComposition} from "@remotion/renderer";
import {contentHash,validateCompiled} from "@apve/scene-compiler";
import type {CompiledVideoDSL} from "@apve/contracts";

type RenderOptions = {
  output:string; scale?:number; concurrency?:number; frame?:number; frameRange?:[number,number];
  mediaPaths?:Record<string,string>; browserExecutable?:string; cacheDir?:string; signal?:AbortSignal;
  onProgress?:(progress:number)=>void;
};
const entryPoint = fileURLToPath(new URL("../../../packages/video-compositions/src/entry.tsx",import.meta.url));
const extensions = new Set([".wav",".mp3",".ogg",".opus",".flac",".m4a",".aac"]);

export function configuredRenderGl(): "angle" | "swangle" | null {
  const gl = process.env.APVE_RENDER_GL ?? "angle";
  return gl === "angle" || gl === "swangle" ? gl : null;
}

async function fileHash(path:string) {
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(path)) hash.update(chunk as Buffer);
  return hash.digest("hex");
}

async function prepareAudio(dsl:CompiledVideoDSL, workdir:string, mediaPaths:Record<string,string>) {
  const audioSources:Record<string,string> = {};
  for(const clip of dsl.tracks.filter((track)=>track.kind==="audio").flatMap((track)=>track.clips)) {
    if(!clip.audio) continue;
    const {id,sha256} = clip.audio.artifact;
    const path = Object.hasOwn(mediaPaths,id) ? mediaPaths[id] : undefined;
    if(!path) throw new Error(`Falta el archivo de audio verificado: ${id}`);
    const extension = extname(path).toLowerCase();
    if(!extensions.has(extension) || await fileHash(path)!==sha256) throw new Error(`El audio no coincide con el manifiesto: ${id}`);
    const target = `${sha256}${extension}`;
    await copyFile(path,resolve(workdir,target));
    audioSources[id] = `/public/${target}`;
  }
  return audioSources;
}

async function fileExists(path:string) {
  try {return (await stat(path)).isFile();}
  catch(error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
    return false;
  }
}

export async function renderVideo(input:unknown,options:RenderOptions) {
  validateCompiled(input);
  const {scale=1,concurrency=2,frame,frameRange,browserExecutable,cacheDir,mediaPaths={},signal,onProgress} = options;
  signal?.throwIfAborted();
  if(!Number.isFinite(scale) || scale<=0 || scale>1 || !Number.isInteger(concurrency) || concurrency<1 || concurrency>12) throw new RangeError("Escala o concurrencia fuera de rango");
  if(frame!==undefined && (!Number.isInteger(frame) || frame<0 || frame>=input.durationInFrames || frameRange)) throw new RangeError("Fotograma fuera del video");
  if(frameRange && (!frameRange.every(Number.isInteger) || frameRange[0]<0 || frameRange[1]<frameRange[0] || frameRange[1]>=input.durationInFrames)) throw new RangeError("Rango de render inválido");
  if (frame === undefined && (Math.floor(input.width * scale) % 2 || Math.floor(input.height * scale) % 2 || input.width * scale < 2 || input.height * scale < 2)) {
    throw new RangeError("H.264 requiere dimensiones pares después de aplicar la escala");
  }
  const gl = configuredRenderGl();
  if (!gl) throw new RangeError("APVE_RENDER_GL admite angle y swangle");
  const chromiumOptions = {gl};

  const output = resolve(options.output);
  await mkdir(dirname(output),{recursive:true});
  const temporary = resolve(dirname(output),`.apve-${randomUUID()}${frame===undefined ? ".mp4" : ".png"}`);
  const workdir = await mkdtemp(resolve(tmpdir(),"apve-render-"));
  const {cancel,cancelSignal} = makeCancelSignal();
  const cacheKey = contentHash({input,scale,frame,frameRange,chromiumOptions,browserExecutable,platform:process.platform,arch:process.arch,engineVersion:"4.0.547",ffmpegProfile:"h264-crf20-aac"});
  const cache = cacheDir ? resolve(cacheDir,`${cacheKey}${frame===undefined ? ".mp4" : ".png"}`) : undefined;
  signal?.addEventListener("abort",cancel,{once:true});
  try {
    const audioSources = await prepareAudio(input,workdir,mediaPaths);
    signal?.throwIfAborted();
    if(cache && await fileExists(cache)) {
      await copyFile(cache,temporary);
      signal?.throwIfAborted();
      await rename(temporary,output);
      onProgress?.(1);
      return {output,cacheKey,cacheHit:true};
    }

    const serveUrl = await bundle({
      entryPoint,publicDir:workdir,
      webpackOverride:(config)=>({...config, resolve:{...config.resolve,extensionAlias:{...config.resolve?.extensionAlias,".js":[".js",".ts",".tsx"]}}}),
    });
    signal?.throwIfAborted();
    try {
      const inputProps = {dsl:input,audioSources};
      const browser = browserExecutable ? {browserExecutable} : {};
      const composition = await selectComposition({serveUrl,id:"APVEGenerator",inputProps,chromiumOptions,...browser});
      signal?.throwIfAborted();
      if(frame===undefined) {
        await renderMedia({
          serveUrl,composition,inputProps,outputLocation:temporary,codec:"h264",audioCodec:"aac",enforceAudioTrack:true,
          crf:20,concurrency,scale,cancelSignal,chromiumOptions,...browser,...(frameRange ? {frameRange} : {}),
          ...(onProgress ? {onProgress:({progress}:{progress:number}) => onProgress(progress)} : {}),
        });
      } else {
        await renderStill({serveUrl,composition,inputProps,output:temporary,frame,scale,cancelSignal,chromiumOptions,...browser});
      }
    } finally {
      await rm(serveUrl,{recursive:true,force:true});
    }
    signal?.throwIfAborted();
    if(cache) {
      await mkdir(dirname(cache),{recursive:true});
      const staging = `${cache}.${randomUUID()}.tmp`;
      try {
        await copyFile(temporary,staging);
        await rename(staging,cache);
      } finally {
        await rm(staging,{force:true});
      }
    }
    await rename(temporary,output);
    onProgress?.(1);
    return {output,cacheKey,cacheHit:false};
  } finally {
    signal?.removeEventListener("abort",cancel);
    await rm(temporary,{force:true});
    await rm(workdir,{recursive:true,force:true});
  }
}
