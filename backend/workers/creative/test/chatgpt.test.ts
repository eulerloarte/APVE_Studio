import {afterEach,expect,it,vi} from "vitest";
import type {CreativeNarrative} from "@apve/contracts";
import {ChatGPTNarrativeAdapter} from "../src/chatgpt.js";
import {creativeOutput} from "../src/structured.js";

const narrative:CreativeNarrative={
  schemaVersion:"1.0.0",narrative:"Datos del turno",
  units:[{id:"inicio",narrativePurpose:"Presentar datos",estimatedDurationSeconds:5,datasetIds:[],intent:{}}],
};
const selection={model:"modelo-simulado",reasoningEffort:"high"} as const;
const authorization=()=>Response.json({accessToken:"access-simulado",...selection});
const signal=new AbortController().signal;

afterEach(()=>vi.unstubAllEnvs());

function adapter(request:typeof fetch) {
  vi.stubEnv("APVE_API_URL","http://127.0.0.1:8000");
  vi.stubEnv("APVE_INTERNAL_TOKEN","worker-simulado");
  return new ChatGPTNarrativeAdapter("job-prueba",12,10,selection,request);
}

it("uses the leased credential and streams only the structured narrative",async()=>{
  const completed={
    type:"response.completed",response:{
      id:"resp_demo",model:"modelo-simulado",usage:{
        input_tokens:41,output_tokens:27,input_tokens_details:{cached_tokens:2},
      },
      output:[{type:"message",role:"assistant",content:[
        {type:"output_text",text:JSON.stringify(creativeOutput.narrative.encode(narrative))},
      ]}],
    },
  };
  const frame=`event: response.completed\r\ndata: ${JSON.stringify(completed)}\r\n\r\n`;
  const request=vi.fn<typeof fetch>()
    .mockResolvedValueOnce(authorization())
    .mockResolvedValueOnce(new Response(new ReadableStream({
      start(controller){
        const buffer=new TextEncoder().encode(frame);
        controller.enqueue(buffer.slice(0,21));
        controller.enqueue(buffer.slice(21));
        controller.close();
      },
    })));
  await expect(adapter(request).generateNarrative("Brief estructurado",signal)).resolves.toMatchObject({
    value:narrative,sessionId:"resp_demo",usage:{input_tokens:41,output_tokens:27,cached_input_tokens:2},
  });
  const [local,localOptions]=request.mock.calls[0]!;
  expect(String(local)).toBe("http://127.0.0.1:8000/internal/v1/jobs/job-prueba/chatgpt-access?fencing_token=12");
  expect(localOptions?.headers).toEqual({Authorization:"Bearer worker-simulado"});
  const [remote,options]=request.mock.calls[1]!;
  expect(String(remote)).toBe("https://api.openai.com/v1/responses");
  expect(options?.headers).toMatchObject({Authorization:"Bearer access-simulado"});
  const payload=JSON.parse(String(options?.body));
  expect(payload).toMatchObject({
    model:"modelo-simulado",reasoning:{effort:"high"},store:false,stream:true,input:[{content:"Brief estructurado"}],
    text:{format:{type:"json_schema",strict:true}},
  });
  expect(payload).not.toHaveProperty("tools");
  expect(request).toHaveBeenCalledTimes(2);
});

it("does not contact OpenAI when the lease cannot obtain authorized access",async()=>{
  const request=vi.fn<typeof fetch>().mockResolvedValueOnce(
    Response.json({code:"CHATGPT_PLAN_AUTHORIZATION_UNVERIFIED"},{status:503}),
  );
  await expect(adapter(request).generateNarrative("Guion",signal)).rejects.toMatchObject({status:"WAITING_FOR_AUTH"});
  expect(request).toHaveBeenCalledTimes(1);
});

it("rejects a worker credential issued for a different model or effort",async()=>{
  const request=vi.fn<typeof fetch>().mockResolvedValueOnce(
    Response.json({accessToken:"access-simulado",model:"otro-modelo",reasoningEffort:"high"}),
  );
  await expect(adapter(request).generateNarrative("Guion",signal)).rejects.toMatchObject({
    code:"CHATGPT_SETTINGS_MISMATCH",
  });
  expect(request).toHaveBeenCalledTimes(1);
});

it("classifies quota errors inside a stream and rejects streams without completion",async()=>{
  const failed=JSON.stringify({type:"response.failed",response:{
    error:{code:"subscription_sharing_usage_limit_exceeded"},
  }});
  const request=vi.fn<typeof fetch>().mockResolvedValueOnce(authorization())
    .mockResolvedValueOnce(new Response(`data: ${failed}\n\n`))
    .mockResolvedValueOnce(authorization())
    .mockResolvedValueOnce(new Response('data: {"type":"response.output_text.delta"}\n\n'));
  const provider=adapter(request);
  await expect(provider.generateNarrative("Guion",signal)).rejects.toMatchObject({status:"WAITING_FOR_QUOTA"});
  await expect(provider.generateNarrative("Guion",signal)).rejects.toMatchObject({code:"CHATGPT_OUTPUT_INVALID"});
});

it("preserves observed token totals when an incomplete response omits cache details",async()=>{
  const incomplete=JSON.stringify({type:"response.incomplete",response:{
    id:"resp_incomplete", model:selection.model, usage:{input_tokens:41,output_tokens:27},
  }});
  const request=vi.fn<typeof fetch>().mockResolvedValueOnce(authorization())
    .mockResolvedValueOnce(new Response(`data: ${incomplete}\n\n`));
  await expect(adapter(request).generateNarrative("Guion",signal)).rejects.toMatchObject({
    code:"CHATGPT_OUTPUT_INVALID",observed:{sessionId:"resp_incomplete",usage:{input_tokens:41,output_tokens:27}},
  });
});
