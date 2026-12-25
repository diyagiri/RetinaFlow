import { createContext } from "react";
import type { Role } from "./api";

/** Switch to another person and open their first screen. App provides it. */
export const SwitchRole = createContext<(r: Role) => void>(() => {});
