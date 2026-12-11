// Partial plotly.js bundle for the charts: the core (with the scatter trace)
// and the bar trace, the only chart types RackCast draws. Built by build.mjs.

import Plotly from "plotly.js/lib/core";
import bar from "plotly.js/lib/bar";

Plotly.register([bar]);

export default Plotly;
