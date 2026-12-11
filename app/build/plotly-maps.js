// The map traces, loaded only when a page draws its first map: they bring
// MapLibre GL, the largest part of plotly.js. They register on the same
// Plotly object as the charts bundle (shared chunk). Built by build.mjs.

import Plotly from "./plotly-charts.js";
import choroplethmap from "plotly.js/lib/choroplethmap";
import scattermap from "plotly.js/lib/scattermap";

Plotly.register([choroplethmap, scattermap]);

export default Plotly;
