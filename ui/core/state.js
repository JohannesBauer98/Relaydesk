import { newRunFilters } from "./filters.js";

const session = {
  me: null, state: null, page: "", id: 0, step: 0, outsideRun: null,
  syncId: 0, loading: false, lastMarkup: "", runFilters: newRunFilters(),
};

export { session };
