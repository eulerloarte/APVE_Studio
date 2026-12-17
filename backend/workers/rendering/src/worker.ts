import {constants} from "node:fs";
import {access,mkdir,stat,writeFile} from "node:fs/promises";
import {resolve} from "node:path";
import {parseContract} from "@apve/contracts";
import {compilePlan,CompileError,validateCompiled} from "@apve/scene-compiler";
import {consumeJobs,makeArtifact,readJsonArtifact,readStorage,storagePath,type JobContext} from "@apve/messaging";
import {configuredRenderGl,renderVideo} from "./render.js";

async function execute({job,input,signal,publicStorage,notify}:JobContext) {
  await mkdir(storagePath(publicStorage,input.workDirectory),{recursive:true});
  if(job.type==="render.compile") {
    if (input.registryValidationError) throw new CompileError("RESOURCE_NOT_APPROVED",input.registryValidationError);
    const manifest=input.artifacts.find((item)=>item.uri.endsWith("/audio.json"));
    const alignment=input.artifacts.find((item)=>item.uri.endsWith("/alignment.json"));
    const captions=input.artifacts.find((item)=>item.uri.endsWith("/captions.json"));
    const narration=manifest && alignment ? {
      manifest:parseContract("audio-manifest",await readJsonArtifact(publicStorage,manifest)),
      alignment:parseContract("word-alignment",await readJsonArtifact(publicStorage,alignment)),
      ...(captions ? {captions:parseContract("caption-track",await readJsonArtifact(publicStorage,captions))} : {}),
    } : undefined;
    const registry=input.registrySnapshot ? parseContract("registry-snapshot",input.registrySnapshot) : undefined;
    const dsl=compilePlan(input.plan,{
      ...(narration ? {narration} : {}),...(registry ? {registry} : {}),
    });
    const uri=`${input.workDirectory}/compiled.json`;
    await writeFile(storagePath(publicStorage,uri),`${JSON.stringify(dsl,null,2)}\n`,"utf8");
    return {status:"SUCCEEDED" as const,artifacts:[await makeArtifact(publicStorage,uri,"application/json")]};
  }
  const dsl=input.dsl ?? await (async()=>{
    const artifact=input.artifacts.find((item)=>item.uri.endsWith("/compiled.json"));
    return artifact ? readJsonArtifact(publicStorage,artifact) : undefined;
  })();
  validateCompiled(dsl);
  const mediaPaths:Record<string,string> = {};
  for (const track of dsl.tracks.filter((item)=>item.kind==="audio")) {
    for (const clip of track.clips) {
      if (clip.audio) mediaPaths[clip.audio.artifact.id]=await readStorage(publicStorage,clip.audio.artifact.uri);
    }
  }
  const preview=job.type==="render.preview";
  const uri=`${input.workDirectory}/${preview ? "preview" : "final"}.mp4`;
  const browser=process.env.APVE_BROWSER_EXECUTABLE;
  let last=-1;
  await renderVideo(dsl,{
    output:storagePath(publicStorage,uri),scale:preview?.5:1,concurrency:Number(process.env.APVE_RENDER_CONCURRENCY ?? "2"),
    signal,mediaPaths,cacheDir:resolve(publicStorage,"cache","video"),...(browser ? {browserExecutable:browser} : {}),
    onProgress:(progress)=>{const percent=Math.floor(progress*10)*10;if(percent>last){last=percent;notify(percent);}},
  });
  return {status:"SUCCEEDED" as const,artifacts:[await makeArtifact(publicStorage,uri,"video/mp4")]};
}

await consumeJobs({
  id:"render-worker",types:["render.compile","render.preview","render.final"],handler:execute,
  readiness:async()=>{
    const concurrency=Number(process.env.APVE_RENDER_CONCURRENCY ?? "2");
    const browser=process.env.APVE_BROWSER_EXECUTABLE;
    const browserAvailable=!browser || await Promise.all([stat(browser),access(browser,constants.X_OK)])
      .then(([info])=>info.isFile(),()=>false);
    const issue=!browserAvailable ? "RENDER_BROWSER_UNAVAILABLE" :
      !configuredRenderGl() || !Number.isInteger(concurrency) || concurrency<1 || concurrency>12 ? "RENDER_CONFIGURATION_INVALID" : null;
    return {checks:{"render.compile":null,"render.preview":issue,"render.final":issue}};
  },
});
