import {Composition,registerRoot} from "remotion";
import type {CompiledVideoDSL} from "@apve/contracts";
import {GeneratorComposition,type CompositionProps} from "./index.js";

const emptyPreview: CompiledVideoDSL = {
  schemaVersion:"1.0.0",width:1080,height:1920,fps:30,durationInFrames:1,seed:1,tracks:[],
  registrySnapshot:{schemaVersion:"1.0.0",id:"studio",createdAt:"1970-01-01T00:00:00Z",resources:[]},
  renderManifest:{schemaVersion:"1.0.0",id:"studio",createdAt:"1970-01-01T00:00:00Z",compilerVersion:"1.0.0",registrySnapshotId:"studio",sourceHash:"0".repeat(64)},
};

function Root() {
  return <Composition
    id="APVEGenerator"
    component={GeneratorComposition}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={1}
    defaultProps={{dsl:emptyPreview} as CompositionProps}
    calculateMetadata={({props})=>({width:props.dsl.width,height:props.dsl.height,fps:props.dsl.fps,durationInFrames:props.dsl.durationInFrames,props})}
  />;
}

registerRoot(Root);
