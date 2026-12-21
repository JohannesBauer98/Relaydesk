import { session } from "./state.js";

const admin = () => session.me?.role === "admin";
const canRun = () => admin() || session.me?.role === "operator";

export { admin, canRun };
