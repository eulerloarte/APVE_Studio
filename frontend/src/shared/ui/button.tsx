import {Slot} from "@radix-ui/react-slot";
import type {ComponentPropsWithoutRef} from "react";

type ButtonProps = ComponentPropsWithoutRef<"button"> & {asChild?:boolean;variant?:"primary"|"secondary"|"quiet"|"icon"};

export function Button({asChild=false,variant="secondary",className="",type="button",...props}:ButtonProps) {
  const Component=asChild ? Slot : "button";
  return <Component {...(!asChild ? {type} : {})} className={`ui-button ui-${variant} ${className}`} {...props}/>;
}
