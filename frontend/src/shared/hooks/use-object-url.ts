import {useEffect,useState} from "react";

export function useObjectUrl(blob:Blob|null) {
  const [resource,setResource]=useState<{blob:Blob;src:string}|null>(null);
  useEffect(()=>{
    if(!blob)return;
    const src=URL.createObjectURL(blob);
    setResource({blob,src});
    return ()=>URL.revokeObjectURL(src);
  },[blob]);
  return resource?.blob===blob ? resource.src : undefined;
}
