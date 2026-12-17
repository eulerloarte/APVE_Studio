import { expect, test, vi } from "vitest";
import { parseContract } from "@apve/contracts";
import { planNarrative, resolveNarrator } from "../src/narrative.js";
import { CodexSdkAdapter, type Receipt } from "../src/provider.js";
import type { CreativeBudget } from "../src/budget.js";
import { creativeOutput } from "../src/structured.js";

const sdk = vi.hoisted(() => ({
  configure:vi.fn(), startThread:vi.fn(), runStreamed:vi.fn(),
}));
vi.mock("@openai/codex-sdk", () => ({
  Codex: class {
    constructor(options:unknown) { sdk.configure(options); }
    startThread(options:unknown) {
      sdk.startThread(options);
      return {id:"local-thread",runStreamed:sdk.runStreamed};
    }
  },
}));

const brief=parseContract("production-brief",{
  schemaVersion:"1.0.0",mode:"ASSISTED",topic:"Transición",objective:"Explicar una lectura",
  audience:"Equipo",language:"es",targetDurationSeconds:25,script:"El valor se conserva.",
});
const narrative=parseContract("creative-narrative",{
  schemaVersion:"1.0.0",narrative:"Explicación breve",units:[{
    id:"scene-a",narrativePurpose:"Explicar",estimatedDurationSeconds:25,
    intent:{purpose:"Explanation",sourceSegmentIds:["script-0-21"]},datasetIds:[],
  }],
});
const segment={id:"script-0-21",sourceId:"script",start:0,end:21,text:brief.script!};
const signal=new AbortController().signal;

test("resolves exactly one simulated narrative provider and refuses a missing authorization", async () => {
  const operations:string[]=[];
  const received:Receipt<typeof narrative>={value:narrative,model:null,sessionId:null,usage:null};
  const codex={generateNarrative:vi.fn().mockResolvedValue(received)};
  const chatGPT={generateNarrative:vi.fn().mockResolvedValue(received)};
  const ledger:Pick<CreativeBudget,"run">={
    run:async(operation,_context,count,callSignal,invoke)=>{
      operations.push(operation);
      expect(count).toBe(0);
      return invoke(callSignal);
    },
  };
  expect(()=>resolveNarrator("CHATGPT",{CODEX_SDK:codex})).toThrow("CHATGPT_PLAN_AUTHORIZATION_UNVERIFIED");
  expect(codex.generateNarrative).not.toHaveBeenCalled();
  const routed=resolveNarrator("CHATGPT",{CHATGPT:chatGPT,CODEX_SDK:codex});
  await expect(planNarrative(brief,[segment],routed,ledger,signal)).resolves.toEqual(narrative);
  expect(codex.generateNarrative).not.toHaveBeenCalled();
  expect(chatGPT.generateNarrative).toHaveBeenCalledOnce();
  expect(chatGPT.generateNarrative).toHaveBeenCalledWith(expect.stringContaining(segment.id),signal);
  await expect(planNarrative({...brief,mode:"MANUAL"},[segment],routed,ledger,signal)).rejects.toThrow("CREATIVE_MODE_DISABLED");
  expect(operations).toEqual(["narrative"]);
});

test("passes only the dedicated runtime environment to the official SDK and requires a completed turn", async () => {
  vi.stubEnv("APVE_INTERNAL_TOKEN","must-not-reach-the-sdk");
  vi.stubEnv("OPENAI_API_KEY","must-not-trigger-a-paid-fallback");
  try {
    const adapter=new CodexSdkAdapter({home:"dedicated-test-home",workspace:"creative-only",model:"test-model",reasoningEffort:"low",timeoutSeconds:5});
    const options=sdk.configure.mock.calls[0]?.[0] as {env:Record<string,string>};
    expect(options.env.CODEX_HOME).toBe("dedicated-test-home");
    expect(options.env).not.toHaveProperty("APVE_INTERNAL_TOKEN");
    expect(options.env).not.toHaveProperty("OPENAI_API_KEY");
    expect(sdk.startThread).toHaveBeenCalledWith(expect.objectContaining({
      approvalPolicy:"never",workingDirectory:"creative-only",modelReasoningEffort:"low",webSearchMode:"disabled",
    }));
    const failed=async function*(){
      yield {type:"item.completed",item:{type:"agent_message",text:JSON.stringify(creativeOutput.narrative.encode(narrative))}};
    };
    sdk.runStreamed.mockResolvedValueOnce({events:failed()});
    await expect(adapter.generateNarrative("Test",signal)).rejects.toThrow("CODEX_OUTPUT_INVALID");
    const completed=async function*(){
      yield* failed();
      yield {type:"turn.completed",usage:{input_tokens:1,cached_input_tokens:0,output_tokens:2}};
    };
    sdk.runStreamed.mockResolvedValueOnce({events:completed()});
    const result=await adapter.generateNarrative("Test",signal);
    expect(result.value).toEqual(narrative);
    expect(result.usage?.output_tokens).toBe(2);
  }finally{
    vi.unstubAllEnvs();
  }
});

test("limits the audiovisual turn to composition fields from an existing narrative", async () => {
  const locked=parseContract("creative-plan",{
    schemaVersion:"1.0.0",title:"Lectura",narrative:"Narrativa validada",scenes:[{
      id:"scene-a",narrativePurpose:"Explicación literal",strategy:"composition",
      targetDurationSeconds:25,narration:brief.script,layers:[],
    }],
  });
  const candidate={...locked,scenes:locked.scenes.map((scene)=>({
    ...scene,layers:[{componentId:"typography.animated-title",version:"1.0.0",props:{text:"Lectura"}}],
  }))};
  const contract=creativeOutput.composition(locked);
  expect(JSON.stringify(contract.schema)).not.toMatch(/"narration"|"narrativePurpose"|"storyBeats"/);
  const output=contract.encode(candidate);
  async function* events(){
    yield {type:"item.completed",item:{type:"agent_message",text:JSON.stringify(output)}};
    yield {type:"turn.completed",usage:{input_tokens:1,cached_input_tokens:0,output_tokens:2}};
  }
  sdk.runStreamed.mockResolvedValueOnce({events:events()});
  const adapter=new CodexSdkAdapter({home:"test-only",workspace:"test-only"},locked);
  const result=await adapter.generatePlan("Compón la escena validada.",signal);
  expect(result.value).toEqual(candidate);
  expect(result.value.scenes[0]?.narration).toBe(brief.script);
});
