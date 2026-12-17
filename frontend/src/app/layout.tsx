import type {Metadata} from "next";
import type {ReactNode} from "react";
import "@fontsource-variable/inter";
import "@fontsource-variable/newsreader";
import "./globals.css";
import {Providers} from "../shared/ui/providers.js";

export const metadata:Metadata = {
  title:"APVE Studio · Generator",
  description:"Estudio local de producción audiovisual procedural.",
};

export default function RootLayout({children}:{children:ReactNode}) {
  return <html lang="es"><body><Providers>{children}</Providers></body></html>;
}
