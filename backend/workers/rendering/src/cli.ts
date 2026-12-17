import {readFile,writeFile} from "node:fs/promises";
import {parseArgs} from "node:util";
import {parseContract} from "@apve/contracts";
import {compilePlan} from "@apve/scene-compiler";
import {renderVideo} from "./render.js";

const {positionals:[command,source,destination],values} = parseArgs({
  allowPositionals:true,
  options:{
    frame:{type:"string"},scale:{type:"string"},concurrency:{type:"string"},browser:{type:"string"},
    cache:{type:"string"},media:{type:"string"},narration:{type:"string"},range:{type:"string"},registry:{type:"string"},cinematic:{type:"string"},
  },
});
if(!source || !destination || !["compile","render","produce"].includes(command ?? "")) {
  throw new Error("Uso: render <compile|render|produce> <plan-o-dsl.json> <salida> [--frame N] [--scale N] [--narration JSON] [--media JSON]");
}
const input:unknown = JSON.parse(await readFile(source,"utf8"));
const narration = values.narration ? JSON.parse(await readFile(values.narration,"utf8")) : undefined;
const registry = values.registry ? parseContract("registry-snapshot",JSON.parse(await readFile(values.registry,"utf8"))) : undefined;
const cinematic = values.cinematic ? parseContract("cinematic-plan",JSON.parse(await readFile(values.cinematic,"utf8"))) : undefined;
const options = {...(narration ? {narration} : {}),...(registry ? {registry} : {}),...(cinematic ? {cinematic} : {})};
if (command==="compile") {
  const dsl = compilePlan(input,options);
  await writeFile(destination,`${JSON.stringify(dsl,null,2)}\n`,"utf8");
} else {
  const dsl = command==="produce" ? compilePlan(input,options) : input;
  let lastReported = -1;
  const parsedRange = values.range?.split(":").map(Number);
  if(parsedRange && parsedRange.length!==2) throw new Error("El rango usa inicio:fin (inclusivo)");
  const result = await renderVideo(dsl,{
    output:destination,
    ...(values.frame===undefined ? {} : {frame:Number(values.frame)}),
    ...(values.scale===undefined ? {} : {scale:Number(values.scale)}),
    ...(values.concurrency===undefined ? {} : {concurrency:Number(values.concurrency)}),
    ...(values.browser ? {browserExecutable:values.browser} : {}),
    ...(values.cache ? {cacheDir:values.cache} : {}),
    ...(values.media ? {mediaPaths:JSON.parse(await readFile(values.media,"utf8"))} : {}),
    ...(parsedRange ? {frameRange:[parsedRange[0] ?? NaN,parsedRange[1] ?? NaN]} : {}),
    onProgress:(progress)=>{
      const current = Math.floor(progress*10)*10;
      if(current>lastReported) {lastReported=current;process.stderr.write(`Render ${current}%\n`);}
    },
  });
  process.stdout.write(`${JSON.stringify(result)}\n`);
}
