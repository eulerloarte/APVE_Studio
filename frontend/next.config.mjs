import {fileURLToPath} from "node:url";

const dependencies = [
  "characters", "component-registry", "contracts", "data-visualization", "motion", "scene-compiler",
  "templates", "typography", "video-compositions", "visual-2d", "visual-3d",
];
export default {
  poweredByHeader:false,
  agentRules:false,
  devIndicators:false,
  ...(process.env.APVE_STUDIO_STANDALONE === "1" ? {output:"standalone"} : {}),
  outputFileTracingRoot:fileURLToPath(new URL("../",import.meta.url)),
  transpilePackages:dependencies.map((name)=>`@apve/${name}`),
  turbopack:{root:fileURLToPath(new URL("../",import.meta.url))},
  webpack(config){
    config.resolve.extensionAlias = {...config.resolve.extensionAlias,".js":[".js",".ts",".tsx"]};
    return config;
  },
};

