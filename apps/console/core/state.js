import { newRunFilters } from "./filters.js";

// Poll generations change on refresh. The epoch changes only at an account boundary.
export const session = {
  me: null,
  state: null,
  epoch: 0,
  syncId: 0,
  loading: false,
};

export const view = {};
export function resetView() {
  Object.assign(view, {
    page: "",
    id: 0,
    step: 0,
    editor: null,
    rename: null,
    outsideRun: null,
    lastMarkup: "",
    lastRoute: "",
    runFilters: newRunFilters(),
  });
}
resetView();
