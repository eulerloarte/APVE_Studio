import {createHash,randomUUID} from "node:crypto";
import {constants,createReadStream} from "node:fs";
import {access,readFile,realpath,stat,writeFile} from "node:fs/promises";
import {isAbsolute,relative,resolve,sep} from "node:path";
import {setTimeout as sleep} from "node:timers/promises";
import {fileURLToPath} from "node:url";
import {connect,type ConfirmChannel,type ConsumeMessage} from "amqplib";
import {parseContract,type ArtifactReference,type JobResult,type MessageEnvelope,type NarrativeSegment,type ProductionJob} from "@apve/contracts";

export type WorkInput = {brief:unknown;plan:unknown;dsl:unknown;stage:string;workDirectory:string;artifacts:Array<ArtifactReference & {kind?:string}>;registrySnapshot?:unknown;registryValidationError?:string;creativeCatalog?:unknown;narrativeSegments?:NarrativeSegment[];narrativePlan?:unknown;creativeWorkUnit?:unknown;editorialCheckpoint?:unknown;audioCheckpoint?:unknown;creativeSynchronization?:unknown;creativeKnowledge?:unknown;editorialWorkflow?:boolean};
type Lease = {fencingToken:number;leaseSeconds:number};
export type JobContext = {
  job:ProductionJob;input:WorkInput;signal:AbortSignal;publicStorage:string;fencingToken:number;attempt:number;
  notify:(progress:number)=>void;
};
type HandlerResult = Pick<JobResult,"status"|"artifacts"|"diagnostics"|"creativeUnit">;
export type ModelAvailability = {
  slug:string;displayName:string;reasoningEfforts:string[];defaultReasoningEffort?:string;
};
type Availability = {
  checks:Partial<Record<ProductionJob["type"],string|null>>;codexModels?:ModelAvailability[];
};
type Worker = {
  id:string;types:ProductionJob["type"][];handler:(context:JobContext)=>Promise<HandlerResult>;
  concurrency?:number;
  chatgptNarrativeSettings?:boolean;
  readiness:(signal:AbortSignal)=>Promise<Availability>;
};
type Settings = {rabbitUrl:string;apiUrl:string;token:string;publicStorage:string};

class ApiError extends Error {
  constructor(readonly status:number) {super(`API interna respondió ${status}`);}
}

function config():Settings {
  const {RABBITMQ_URL,APVE_API_URL,APVE_INTERNAL_TOKEN,APVE_STORAGE_DIR} = process.env;
  if(!RABBITMQ_URL || !APVE_INTERNAL_TOKEN || !APVE_STORAGE_DIR) throw new Error("Configura RABBITMQ_URL, APVE_INTERNAL_TOKEN y APVE_STORAGE_DIR");
  const api = new URL(APVE_API_URL ?? "http://127.0.0.1:8000");
  if (!["http:","https:"].includes(api.protocol) || api.username || api.password || api.search || api.hash) throw new Error("APVE_API_URL no es una base HTTP válida");
  return {rabbitUrl:RABBITMQ_URL,apiUrl:api.origin,token:APVE_INTERNAL_TOKEN,publicStorage:resolve(fileURLToPath(new URL("../../../../",import.meta.url)),APVE_STORAGE_DIR)};
}

export function storagePath(root:string,key:string) {
  if(!key || isAbsolute(key) || key.includes("\\") || key.split("/").some((part)=>!part || part===".." || part===".")) throw new Error("Referencia de almacenamiento inválida");
  const path = resolve(root,key);
  const rel = relative(root,path);
  if (!rel || rel === ".." || rel.startsWith(`..${sep}`) || isAbsolute(rel)) throw new Error("Ruta fuera del almacenamiento APVE");
  return path;
}
export async function readStorage(root:string,uri:string) {
  const target = await realpath(storagePath(root,uri));
  const base = await realpath(root);
  const rel = relative(base,target);
  if (!rel || rel === ".." || rel.startsWith(`..${sep}`) || isAbsolute(rel)) throw new Error("Referencia resuelta fuera del almacenamiento APVE");
  return target;
}

export async function readJsonArtifact(root:string,artifact:ArtifactReference):Promise<unknown> {
  const path = await readStorage(root,artifact.uri);
  const {size} = await stat(path);
  if(size>32*1024*1024) throw new Error("Artefacto JSON fuera del límite");
  const value = await readFile(path);
  if(createHash("sha256").update(value).digest("hex")!==artifact.sha256) throw new Error("Contenido JSON diferente al artefacto registrado");
  return JSON.parse(value.toString("utf8"));
}

export async function makeArtifact(root:string,uri:string,mediaType:string):Promise<ArtifactReference> {
  const path = await readStorage(root,uri);
  const digest = createHash("sha256");
  for await(const value of createReadStream(path)) digest.update(value as Buffer);
  return {id:randomUUID(),uri,sha256:digest.digest("hex"),mediaType,byteSize:(await stat(path)).size};
}

async function request(settings:Settings,id:string,resource:string, method:string, data?:unknown):Promise<unknown> {
  const response = await fetch(`${settings.apiUrl}/internal/v1/jobs/${encodeURIComponent(id)}/${resource}`,{
    method,redirect:"error",headers:{"Authorization":`Bearer ${settings.token}`,"Content-Type":"application/json"},
    ...(data!==undefined ? {body:JSON.stringify(data)} : {}),signal:AbortSignal.timeout(10_000),
  });
  if(!response.ok) throw new ApiError(response.status);
  if(response.status===204) return undefined;
  return response.json();
}

async function publishResult(channel:ConfirmChannel,source:MessageEnvelope,job:ProductionJob,result:HandlerResult,fencingToken:number) {
  const message:MessageEnvelope = {
    ...source,message_id:randomUUID(),message_type:"production.job-result",causation_id:source.message_id,
    idempotency_key:`result:${job.id}:${fencingToken}`,created_at:new Date().toISOString(),
    payload:{schemaVersion:"1.0.0",jobId:job.id,productionId:job.productionId,planVersion:job.planVersion,executionVersion:job.executionVersion,fencingToken,...result},
  };
  parseContract("message-envelope",message);
  await new Promise<void>((done,fail) => {
    channel.publish("apve.events","production.job-result.v1",Buffer.from(JSON.stringify(message)),{
      contentType:"application/json",deliveryMode:2,messageId:message.message_id,correlationId:message.correlation_id,mandatory:true,
    }, (error:unknown)=>error ? fail(error) : done());
  });
}

function report(kind:string,fields:Record<string,string|number|boolean>) {
  process.stderr.write(`${JSON.stringify({level:kind,...fields})}\n`);
}

async function reportAvailability(worker:Worker,settings:Settings,instance:string,signal:AbortSignal) {
  while(!signal.aborted) {
    try {
      const storageAvailable=await access(settings.publicStorage,constants.R_OK|constants.W_OK).then(()=>true,()=>false);
      const availability=storageAvailable ? await worker.readiness(AbortSignal.any([signal,AbortSignal.timeout(12_000)]))
        : {checks:Object.fromEntries(worker.types.map((kind)=>[kind,"WORKER_STORAGE_UNAVAILABLE"]))};
      const response=await fetch(`${settings.apiUrl}/internal/v1/workers/availability`,{
        method:"PUT",redirect:"error",headers:{"Authorization":`Bearer ${settings.token}`,"Content-Type":"application/json"},
        body:JSON.stringify({workerId:instance,...availability,...(worker.chatgptNarrativeSettings ? {chatgptNarrativeSettings:true} : {})}),
        signal:AbortSignal.any([signal,AbortSignal.timeout(5_000)]),
      });
      if(!response.ok) throw new ApiError(response.status);
      const heartbeat=process.env.APVE_WORKER_HEARTBEAT;
      if(heartbeat)await writeFile(heartbeat,"");
    } catch(error) {
      if(!signal.aborted) report("error",{worker:worker.id,errorType:error instanceof Error ? error.name : "Exception",availability:false});
    }
    await sleep(20_000,undefined,{signal}).catch(()=>undefined);
  }
}

async function handle(channel:ConfirmChannel,worker:Worker,settings:Settings,message:ConsumeMessage,closing:AbortSignal) {
  let envelope:MessageEnvelope,job:ProductionJob;
  try {
    if(message.content.byteLength>2_000_000) throw new Error("Mensaje demasiado grande");
    envelope=parseContract("message-envelope",JSON.parse(message.content.toString("utf8")));
    if(envelope.message_type!=="production.job") throw new Error("Tipo de sobre inválido");
    job=parseContract("production-job",envelope.payload);
    if(!worker.types.includes(job.type) || envelope.job_id!==job.id || envelope.production_id!==job.productionId || envelope.plan_version!==job.planVersion || envelope.execution_version!==job.executionVersion || message.fields.routingKey!==`${job.type}.v1`) throw new Error("Envelope y comando inconsistentes");
  } catch {
    channel.reject(message,false);
    return;
  }
  try {
    const lease = await request(settings,job.id,"lease","POST",{workerId:worker.id,attempt:envelope.attempt}) as Lease;
    if(!Number.isInteger(lease.fencingToken) || lease.fencingToken<1 || !Number.isFinite(lease.leaseSeconds) || lease.leaseSeconds<1) throw new Error("Lease inválido");
    const control = new AbortController();
    const heartbeatSignal = AbortSignal.any([control.signal,closing]);
    let executionFinished = false;
    const heartbeat = (async()=>{
      while(!heartbeatSignal.aborted) {
        await sleep(Math.max(250,lease.leaseSeconds*1000/3),undefined,{signal:heartbeatSignal});
        if(executionFinished) return;
        await request(settings,job.id,"heartbeat","POST",{fencingToken:lease.fencingToken});
      }
    })().catch((error:unknown)=>{
      if(!heartbeatSignal.aborted) control.abort(error);
    });
    try {
      const input = await request(settings,job.id,`input?fencing_token=${lease.fencingToken}`,"GET") as WorkInput;
      const leaseDirectory = `jobs/${job.id}/${lease.fencingToken}`;
      if(input.workDirectory!==leaseDirectory) throw new Error("Directorio no coincide con lease");
      const notify = (progress:number)=>report("info",{worker:worker.id,job:job.id,progress});
      let outcome:HandlerResult;
      try {
        outcome = await worker.handler({job,input,signal:heartbeatSignal,publicStorage:settings.publicStorage,fencingToken:lease.fencingToken,attempt:envelope.attempt,notify});
      } catch(error) {
        heartbeatSignal.throwIfAborted();
        if (error instanceof Error) report("error",{worker:worker.id,job:job.id,errorType:error.name});
        const diagnostic = error instanceof Error && "code" in error && typeof error.code==="string" && /^[A-Z_]+$/.test(error.code);
        outcome={status:"FAILED",artifacts:[],diagnostics:[{code:diagnostic ? String(error.code) : "WORKER_FAILED",message:diagnostic ? error.message.slice(0,512) : "Falló la ejecución local del trabajo.",severity:"error"}]};
      }
      heartbeatSignal.throwIfAborted();
      await publishResult(channel,envelope,job,outcome,lease.fencingToken);
      channel.ack(message);
    } finally {
      executionFinished=true;
      control.abort();
      await heartbeat;
    }
  } catch(error) {
    if(error instanceof ApiError && [404,409,410].includes(error.status)) {
      channel.ack(message);
      return;
    }
    report("error",{worker:worker.id,job:job.id,errorType:error instanceof Error ? error.name : "Exception"});
    if (!closing.aborted) await sleep(750,undefined,{signal:closing}).catch(()=>undefined);
    channel.nack(message,false,true);
  }
}

export async function consumeJobs(worker:Worker) {
  const settings=config();
  const closing=new AbortController();
  for(const signal of ["SIGINT","SIGTERM"] as const) process.once(signal,()=>closing.abort());
  while(!closing.signal.aborted) {
    try {
      const connection=await connect(settings.rabbitUrl);
      connection.on("error",()=>undefined);
      const channel=await connection.createConfirmChannel();
      channel.on("error",()=>undefined);
      channel.on("return",(message)=>report("error",{worker:worker.id,unrouted:message.properties.messageId ?? "unknown"}));
      const instance=`${worker.id.split("-")[0]}-${randomUUID()}`;
      const availability=new AbortController();
      try {
        for(const exchange of ["apve.commands","apve.events","apve.dead-letter"]) await channel.assertExchange(exchange,"topic",{durable:true});
        await channel.prefetch(worker.concurrency ?? 1,worker.concurrency!==undefined);
        for(const type of worker.types) {
          const queue=`apve.${type}`;
          const key=`${type}.v1`;
          await channel.assertQueue(queue,{durable:true,deadLetterExchange:"apve.dead-letter"});
          await channel.assertQueue(`${queue}.dead-letter`,{durable:true});
          await channel.bindQueue(`${queue}.dead-letter`,"apve.dead-letter",key);
          await channel.bindQueue(queue,"apve.commands",key);
          await channel.consume(queue,(message)=>{
            if(message) void handle(channel,worker,settings,message,closing.signal).catch(()=>report("error",{worker:worker.id,deliveryLost:true}));
          },{consumerTag:`${instance}:${type}`});
        }
        report("info",{worker:worker.id,ready:true});
        channel.once("close",()=>availability.abort());
        const availabilityTask=reportAvailability(worker,settings,instance,AbortSignal.any([closing.signal,availability.signal]));
        await new Promise<void>((done)=>{
          if (closing.signal.aborted) {done();return;}
          const closed=()=>{closing.signal.removeEventListener("abort",closed);done();};
          channel.once("close",closed);
          closing.signal.addEventListener("abort",closed,{once:true});
        });
        availability.abort();
        await availabilityTask;
      } finally {
        availability.abort();
        await connection.close().catch(()=>undefined);
      }
    } catch(error) {
      report("error",{worker:worker.id,errorType:error instanceof Error ? error.name : "Exception"});
    }
    if(!closing.signal.aborted) await sleep(1500,undefined,{signal:closing.signal}).catch(()=>undefined);
  }
}
