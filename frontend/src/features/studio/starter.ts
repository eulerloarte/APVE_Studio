import type {CreativePlan} from "@apve/contracts";

const layer=(componentId:string,props:CreativePlan["scenes"][number]["layers"][number]["props"],id:string)=>({componentId,version:"1.0.0",props,id});

export const starterPlan:CreativePlan = {
  schemaVersion:"1.0.0",
  title:"Del comando al fotograma",
  narrative:"Una demostración local del flujo de un motor documental aplicado al movimiento procedural.",
  scenes:[
    {
      id:"apertura",narrativePurpose:"Introducir el motor",strategy:"composition",targetDurationSeconds:14,transition:{kind:"fade",durationInFrames:18},
      layers:[
        layer("typography.animated-title",{kicker:"INGENIERÍA AUDIOVISUAL",text:"Del comando\nal fotograma",subtitle:"Una historia construida con código."},"title"),
        layer("interface.terminal",{title:"apve · terminal",lines:["$ apve compile plan.json","✓ escenas verificadas","✓ recursos versionados","$ apve render timeline.json"]},"terminal"),
        layer("typography.caption-track",{text:"Un plan le da forma a cada fotograma."},"caption"),
      ],
    },
    {
      id:"recursos",narrativePurpose:"Mostrar la biblioteca",strategy:"composition",targetDurationSeconds:14,transition:{kind:"slide",durationInFrames:17},
      layers:[
        layer("typography.animated-title",{kicker:"BIBLIOTECA",text:"Recursos que\nse reutilizan",subtitle:"Cada capa cumple un contrato."},"title"),
        layer("interface.dashboard",{title:"Biblioteca audiovisual",items:[{label:"Terminal",detail:"Texto basado en fotogramas"},{label:"Ciudad 3D",detail:"Geometría procedural"},{label:"Subtítulos",detail:"Texto en zona segura"}]},"panel"),
        layer("character.pixel",{name:"Nora",action:"Walk"},"character"),
      ],
    },
    {
      id:"datos",narrativePurpose:"Presentar datos sintéticos",strategy:"composition",targetDurationSeconds:16,transition:{kind:"fade",durationInFrames:18},
      layers:[
        layer("typography.animated-title",{kicker:"DATOS SINTÉTICOS",text:"Un dato cuenta\nuna historia"},"title"),
        layer("data.bar-chart",{title:"Trabajos completados",unit:"tareas",source:"Serie de demostración APVE",synthetic:true,data:[{label:"Inicio",value:12},{label:"Cola",value:28},{label:"Motor",value:41},{label:"Entrega",value:53}]},"chart"),
        layer("data.kpi-widget",{label:"Total final",value:53,unit:"tareas",source:"Serie de demostración APVE",synthetic:true},"kpi"),
      ],
    },
    {
      id:"ciudad",narrativePurpose:"Mostrar geometría procedural",strategy:"composition",targetDurationSeconds:17,camera:{preset:"camera.dolly-forward"},transition:{kind:"wipe",durationInFrames:20},
      environment:layer("environment.procedural-city",{seed:147,lighting:"dusk"},"city"),
      layers:[
        layer("typography.animated-title",{kicker:"TRES DIMENSIONES",text:"Una ciudad\nde código",subtitle:"Luz, arquitectura y vehículos salen de la misma semilla."},"title"),
        layer("typography.caption-track",{text:"La cámara se evalúa fotograma a fotograma."},"caption"),
      ],
    },
    {
      id:"salida",narrativePurpose:"Cerrar la demostración",strategy:"composition",targetDurationSeconds:14,transition:{kind:"fade",durationInFrames:18},
      layers:[
        layer("typography.animated-title",{kicker:"ENTREGA",text:"Una salida\nreproducible",subtitle:"MP4 vertical · H.264 · 30 FPS"},"title"),
        layer("interface.flow-diagram",{title:"Secuencia de trabajo",items:[{label:"Compilación"},{label:"Composición"},{label:"Control de calidad"}]},"flow"),
        layer("typography.call-to-action",{text:"Compón la siguiente historia"},"cta"),
      ],
    },
  ],
};
