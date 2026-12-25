import { session } from "./state.js";

const admin = () => session.me?.role === "admin";
const canRun = () => admin() || session.me?.role === "operator";

export const permitted = right => session.me?.permissions?.includes(right) ?? admin();
export const orgAdmin = () => session.me?.org_admin ?? admin();
export function visible(key) {
  if (key === "audit") return permitted("audit");
  if (key === "members") return admin() && !!session.state.access;
  if (key === "users") return orgAdmin();
  return true;
}
export { admin, canRun };
