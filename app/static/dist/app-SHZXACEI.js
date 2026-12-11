var _a=Object.defineProperty;var ee=(e,a)=>{for(var t in a)_a(e,t,{get:a[t],enumerable:!0})};var Ma={"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"};function l(e){return String(e??"").replace(/[&<>"']/g,a=>Ma[a])}function f(e,a){e.innerHTML=String(a).replace(/[ \t]+$/gm,"").replace(/\n{2,}/g,`
`)}function p(e,a=document){return a.querySelector(e)}function C(e,a=document){return[...a.querySelectorAll(e)]}function De(e,a){let t;return(...s)=>{clearTimeout(t),t=setTimeout(()=>e(...s),a)}}function He(e){let a=C(".reveal",e);if(!("IntersectionObserver"in window)){a.forEach(s=>s.classList.add("is-visible"));return}let t=new IntersectionObserver(s=>{s.forEach(i=>{i.isIntersecting&&(i.target.classList.add("is-visible"),t.unobserve(i.target))})},{rootMargin:"0px 0px -8% 0px"});a.forEach(s=>t.observe(s))}function z(e){let a=e.dataset.view;return()=>e.dataset.view===a}function R(e){let a=e instanceof Error&&"status"in e&&e.status===503;return`<div class="container"><div class="notice">
    <h2 class="h3">${a?"The data has not been built yet":"Something went wrong"}</h2>
    <p class="caption">${l(e instanceof Error&&e.message||"The request failed.")}</p>
    ${a?'<p class="caption">Run <code>python -m etl.run_pipeline</code> and reload this page.</p>':""}
  </div></div>`}var ge=new Map;function Ea(e){return ge.has(e)||ge.set(e,new Intl.NumberFormat("en-GB",{minimumFractionDigits:e,maximumFractionDigits:e})),ge.get(e)}function o(e,a=0){return e==null||Number.isNaN(e)?"\u2013":Ea(a).format(e)}function A(e,a,t){let s=o(e,a);return s==="\u2013"||!t?s:`${s} ${t}`}function N(e){if(e==null||Number.isNaN(e))return"\u2013";let a=Math.abs(e);return a>=1e9?`${o(e/1e9,2)} bn EUR`:a>=1e8?`${o(e/1e6,0)} M EUR`:a>=1e6?`${o(e/1e6,1)} M EUR`:`${o(e/1e3,0)} k EUR`}function ae(e){return e==null?"\u2013":Math.abs(e)>=1e6?`${o(e/1e6,2)} TWh`:Math.abs(e)>=1e3?`${o(e/1e3,1)} GWh`:`${o(e,0)} MWh`}function Ue(e,a,t=1){if(!e||a===null||a===void 0)return"\u2013";let s=100*(a-e)/e;return`${s>0?"+":s<0?"\u2212":"\xB1"}${o(Math.abs(s),t)} %`}function be(e){let a=e%100;if(a>=11&&a<=13)return`${o(e)}th`;let t={1:"st",2:"nd",3:"rd"};return`${o(e)}${t[e%10]||"th"}`}function Be(e){return e&&e.charAt(0).toUpperCase()+e.slice(1)}var Ve="rackcast-theme",$e=new Set;function O(){return document.documentElement.dataset.theme==="light"?"light":"dark"}function Ye(e){document.querySelectorAll("[data-theme-invert]").forEach(a=>{a.dataset.theme=e==="light"?"dark":"light"})}function ye(e){document.documentElement.dataset.theme=e;try{localStorage.setItem(Ve,e)}catch{}let a=document.querySelector('meta[name="theme-color"]');a&&(a.content=e==="light"?"#C8F135":"#0B3C49");let t=document.getElementById("theme-toggle");t&&t.setAttribute("aria-label",e==="light"?"Switch to dark theme":"Switch to light theme"),Ye(e),$e.forEach(s=>s(e))}function Ge(e){return $e.add(e),()=>$e.delete(e)}function Ze(){ye(O()),document.getElementById("theme-toggle")?.addEventListener("click",()=>{ye(O()==="light"?"dark":"light")}),window.matchMedia?.("(prefers-color-scheme: light)")?.addEventListener?.("change",a=>{let t=null;try{t=localStorage.getItem(Ve)}catch{}t||ye(a.matches?"light":"dark")})}function Ke(){Ye(O())}function we(e=document.documentElement){let a=getComputedStyle(e),t=s=>a.getPropertyValue(s).trim();return{scale:parseFloat(getComputedStyle(document.documentElement).fontSize)/16||1,font:t("--font"),bg:t("--bg"),surface:t("--surface"),ink:t("--ink"),ink2:t("--ink-2"),ink3:t("--ink-3"),line:t("--line"),lineStrong:t("--line-strong"),accentInk:t("--accent-ink"),primary:t("--chart-primary"),series1:t("--chart-series-1"),series2:t("--chart-series-2"),grid:t("--chart-grid"),axis:t("--chart-axis"),muted:t("--chart-muted"),mapLow:t("--map-low"),mapMid:t("--map-mid"),mapHigh:t("--map-high"),mapOff:t("--map-off"),mapLine:t("--map-line")}}var F=new Map,ke=new WeakMap;function Sa(e){let a=ke.get(e),t=()=>{K&&K.purge(e)};a?a.then(t,t):t()}var Ca=document.fonts?document.fonts.ready:Promise.resolve();Ge(()=>{for(let[e,a]of F)e.isConnected?a():F.delete(e)});function H(){for(let e of F.keys())Sa(e);F.clear()}var La={displayModeBar:!1,responsive:!0,scrollZoom:!1},Ta={charts:"/static/vendor/plotly/charts.js",maps:"/static/vendor/plotly/maps.js"},Z={},K=null;function Aa({maps:e=!1}={}){let a=e?"maps":"charts";return Z[a]??(Z[a]=import(Ta[a]).then(t=>K=t.default,()=>{throw delete Z[a],new Error("The charting library could not be loaded.")})),Z[a]}var Ia=new Set(["size","height","ticklen","standoff","xshift","yshift","cornerradius"]),Na=new Set(["geojson","x","y","z","lon","lat","locations","customdata","text","style"]);function se(e,a,t=""){if(a===1||e===null||typeof e!="object")return e;if(Array.isArray(e))return e.map(i=>se(i,a,t));let s={};for(let[i,r]of Object.entries(e)){if(Na.has(i)){s[i]=r;continue}let c=Ia.has(i)||t==="margin"&&"lrtb".includes(i)&&i.length===1||i==="width"&&t==="line";c&&typeof r=="number"?s[i]=r*a:c&&Array.isArray(r)&&r.every(n=>typeof n=="number")?s[i]=r.map(n=>n*a):s[i]=typeof r=="object"?se(r,a,i):r}return s}var te=null;window.addEventListener("resize",()=>{let e=we().scale;if(te!==null&&e!==te)for(let[a,t]of F)a.isConnected&&t();te=e});function ie(e,a){if(console.error(a),!e.isConnected)return;e.classList.remove("skeleton");let t=a instanceof Error&&a.message||"This chart could not be drawn.";f(e,`<p class="chart-failed" role="status">${l(t)} Reload the page to try again.</p>`)}async function j(e,a,t={},{redrawOnTheme:s=!1,afterRender:i,maps:r=!1}={}){try{await Promise.all([Ca,Aa({maps:r})])}catch(n){return ie(e,n),null}let c=async()=>{if(await(ke.get(e)||Promise.resolve()).catch(()=>{}),!e.isConnected)return;let n=we();te=n.scale;let d=a(n),u={data:se(d.data,n.scale),layout:se(d.layout,n.scale)},g=O();s&&e.dataset.theme&&e.dataset.theme!==g&&(K.purge(e),delete e.dataset.bound),e.dataset.theme=g;let k=K.react(e,u.data,u.layout,{...La,...t});ke.set(e,k),await k,i&&i(e)};F.set(e,c);try{await c()}catch(n){return F.delete(e),ie(e,n),null}return e}function re(e,a){let t=e.trim();if(t.startsWith("rgba")||t.startsWith("rgb")){let d=t.replace(/rgba?\(|\)/g,"").split(",").map(u=>u.trim());return`rgba(${d[0]}, ${d[1]}, ${d[2]}, ${a})`}let s=t.replace("#",""),i=s.length===3?s.split("").map(d=>d+d).join(""):s,[r,c,n]=[0,2,4].map(d=>parseInt(i.slice(d,d+2),16));return`rgba(${r}, ${c}, ${n}, ${a})`}function W(e,a={}){let t={paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",font:{family:e.font,size:13,color:e.ink2},margin:{l:8,r:12,t:12,b:8},showlegend:!1,hoverlabel:{bgcolor:e.surface,bordercolor:e.lineStrong,font:{family:e.font,color:e.ink,size:13},align:"left"},xaxis:{showgrid:!1,zeroline:!1,showline:!0,linecolor:e.axis,ticks:"outside",tickcolor:e.axis,ticklen:4,tickfont:{color:e.ink3,size:12},automargin:!0,fixedrange:!0},yaxis:{gridcolor:e.grid,zeroline:!1,showline:!1,tickfont:{color:e.ink3,size:12},automargin:!0,fixedrange:!0}};for(let[s,i]of Object.entries(a))t[s]=typeof i=="object"&&!Array.isArray(i)&&t[s]?{...t[s],...i}:i;return t}function ne(e,{history:a,forecast:t,unit:s,digits:i=1,height:r=380,tickformat:c}){return j(e,n=>{let d=n.primary,u=a.x[a.x.length-1],g=a.y[a.y.length-1],k=[u,...t.x],m=(T,h,$,x)=>({x:[...k,...[...k].reverse()],y:[g,...t[h],...[...t[T]].reverse(),g],type:"scatter",mode:"lines",fill:"toself",fillcolor:re(d,$),line:{width:0},hoverinfo:"skip",name:x}),y=`,.${i}f`;return{data:[m("lower_95","upper_95",.12,"95 % interval"),m("lower_80","upper_80",.22,"80 % interval"),{x:a.x,y:a.y,type:"scatter",mode:"lines",name:"Observed",line:{color:n.ink,width:2},hovertemplate:`<b>%{y:${y}} ${s}</b><br>%{x|%Y}<br>Observed<extra></extra>`},{x:k,y:[g,...t.value],type:"scatter",mode:"lines",name:"Forecast",line:{color:d,width:2.5,dash:"dash"},customdata:[[g,g],...t.value.map((T,h)=>[t.lower_95[h],t.upper_95[h]])],hovertemplate:`<b>%{y:${y}} ${s}</b><br>%{x|%Y}<br>95 %: %{customdata[0]:${y}}\u2013%{customdata[1]:${y}}<extra>Forecast</extra>`}],layout:W(n,{height:r,hovermode:"closest",xaxis:{type:"date",tickformat:c||"%Y"},yaxis:{title:{text:s,font:{size:12,color:n.ink3},standoff:8},tickformat:","},shapes:[{type:"line",xref:"x",yref:"paper",x0:u,x1:u,y0:0,y1:1,line:{color:n.lineStrong,width:1,dash:"dot"}}],annotations:[{x:u,y:1,xref:"x",yref:"paper",text:"FORECAST",showarrow:!1,xanchor:"left",xshift:8,yanchor:"top",font:{size:11,color:n.ink3,family:n.font}}]})}})}function ja(e,a){if(e.length<=a)return e;let t=[""];for(let s of e.split(" ")){let i=t[t.length-1];i&&i.length+s.length+1>a?t.push(s):t[t.length-1]=i?`${i} ${s}`:s}return t.join("<br>")}function Je(e){let a=e.clientWidth||600;return a<420?16:a<640?24:60}function Xe(e,{labels:a,values:t,max:s=100,suffix:i="",height:r}){return j(e,c=>({data:[{type:"bar",orientation:"h",x:t,y:a,marker:{color:c.primary,cornerradius:4},text:t.map(n=>o(n,0)+i),textposition:"outside",cliponaxis:!1,textfont:{color:c.ink,size:13,family:c.font},hovertemplate:`<b>%{x:.1f}${i}</b><br>%{y}<extra></extra>`}],layout:W(c,{height:r||64+a.length*38,bargap:.42,margin:{l:8,r:36,t:4,b:8},xaxis:{range:[0,s*1.04],showline:!1,ticks:"",showgrid:!0,gridcolor:c.grid,tickfont:{color:c.ink3,size:11}},yaxis:{autorange:"reversed",showgrid:!1,ticks:"outside",ticklen:10,tickcolor:"rgba(0,0,0,0)",tickfont:{color:c.ink2,size:13}}})}))}function Qe(e,a){let t=[...a].reverse();return j(e,s=>({data:[{type:"bar",orientation:"h",x:t.map(i=>i.shap),y:t.map(i=>ja(i.label,Je(e))),marker:{color:t.map(i=>i.shap>=0?s.series1:s.series2),cornerradius:4},customdata:t.map(i=>[i.value,i.label]),hovertemplate:"<b>%{x:+.3f}</b> log-odds<br>%{customdata[1]}<br>Value: %{customdata[0]:,.2f}<extra></extra>"}],layout:W(s,{height:64+t.length*(Je(e)<30?52:40),bargap:.42,margin:{l:8,r:16,t:4,b:8},xaxis:{zeroline:!0,zerolinecolor:s.axis,zerolinewidth:1,showline:!1,ticks:"",showgrid:!0,gridcolor:s.grid,title:{text:"Effect on the market-fit log-odds",font:{size:12,color:s.ink3}}},yaxis:{showgrid:!1,ticks:"outside",ticklen:10,tickcolor:"rgba(0,0,0,0)",tickfont:{color:s.ink2,size:13}}})}))}function ea(e,a,t){let s=a.filter((i,r)=>t[r]);return s.length?{shapes:[{type:"rect",xref:"x",yref:"paper",x0:s[0]-.5,x1:s[s.length-1]+.5,y0:0,y1:1,fillcolor:e.muted,opacity:.45,line:{width:0},layer:"below"}],annotations:[{x:s[0]-.5,y:1,xref:"x",yref:"paper",xanchor:"left",yanchor:"top",xshift:8,showarrow:!1,text:"BEYOND THE FORECAST",font:{size:10.5,color:e.ink3,family:e.font}}]}:{shapes:[],annotations:[]}}function aa(e,a){return j(e,t=>{let s=a.year,i=d=>a.staff_cost_eur[d]+a.other_cost_eur[d]+a.network_cost_eur[d],r=s.map((d,u)=>(a.electricity_cost_low_eur[u]+i(u))/1e6),c=s.map((d,u)=>(a.electricity_cost_high_eur[u]+i(u))/1e6),n=ea(t,s,a.extrapolated);return{data:[{x:[...s,...[...s].reverse()],y:[...c,...[...r].reverse()],type:"scatter",mode:"lines",fill:"toself",fillcolor:re(t.series2,.18),line:{width:0},hoverinfo:"skip",name:"80 % price range"},{x:s,y:a.operating_cost_eur.map(d=>d/1e6),type:"scatter",mode:"lines+markers",name:"Operating cost",line:{color:t.series2,width:2.5},marker:{size:7,color:t.series2},customdata:s.map((d,u)=>[r[u],c[u]]),hovertemplate:"<b>%{y:,.1f} M EUR</b> operating cost<br>80 %: %{customdata[0]:,.1f}\u2013%{customdata[1]:,.1f}<extra>%{x}</extra>"},{x:s,y:a.revenue_eur.map(d=>d/1e6),type:"scatter",mode:"lines+markers",name:"Revenue",line:{color:t.series1,width:2.5},marker:{size:7,color:t.series1,symbol:"diamond"},hovertemplate:"<b>%{y:,.1f} M EUR</b> revenue<extra>%{x}</extra>"}],layout:W(t,{height:340,hovermode:"x unified",xaxis:{dtick:s.length>12?4:2,tickformat:"d",tickangle:0},yaxis:{rangemode:"tozero",title:{text:"Million EUR per year",font:{size:12,color:t.ink3},standoff:8}},...n})}})}function ta(e,a){return j(e,t=>{let s=a.year,i=ea(t,s,a.extrapolated);return{data:[{x:[...s,...[...s].reverse()],y:[...a.carbon_footprint_high_t,...[...a.carbon_footprint_low_t].reverse()],type:"scatter",mode:"lines",fill:"toself",fillcolor:re(t.series2,.18),line:{width:0},hoverinfo:"skip",name:"80 % range"},{x:s,y:a.carbon_footprint_t,type:"scatter",mode:"lines+markers",name:"Carbon footprint",line:{color:t.series2,width:2.5},marker:{size:7,color:t.series2},hovertemplate:"<b>%{y:,.0f} t CO2-eq</b> carbon footprint<extra>%{x}</extra>"},{x:s,y:a.indirect_emissions_t,type:"scatter",mode:"lines+markers",name:"Indirect emissions",line:{color:t.series1,width:2.5},marker:{size:7,color:t.series1,symbol:"diamond"},hovertemplate:"<b>%{y:,.0f} t CO2-eq</b> indirect emissions<extra>%{x}</extra>"}],layout:W(t,{height:340,hovermode:"x unified",xaxis:{dtick:s.length>12?4:2,tickformat:"d",tickangle:0},yaxis:{rangemode:"tozero",tickformat:",",title:{text:"t CO2-eq per year",font:{size:12,color:t.ink3},standoff:8}},...i})}})}function sa(e,a){let t=[...a].sort((s,i)=>i.mape_pct-s.mape_pct);return j(e,s=>({data:[{type:"bar",orientation:"h",x:t.map(i=>i.mape_pct),y:t.map(i=>i.method.replace("_"," ")),marker:{color:t.map(i=>i.selected?s.primary:s.muted),cornerradius:4},text:t.map(i=>`${o(i.mape_pct,2)} %${i.selected?"  SELECTED":""}`),textposition:"outside",cliponaxis:!1,textfont:{color:s.ink,size:12.5,family:s.font},hovertemplate:"<b>%{x:.2f} %</b> MAPE<br>%{y}<extra></extra>"}],layout:W(s,{height:60+t.length*44,bargap:.4,margin:{l:8,r:16,t:4,b:8},xaxis:{range:[0,Math.max(...t.map(i=>i.mape_pct))*1.65],showline:!1,ticks:"",showgrid:!0,gridcolor:s.grid,title:{text:"Backtest MAPE (%)",font:{size:12,color:s.ink3}}},yaxis:{showgrid:!1,tickfont:{color:s.ink2,size:13}}})}))}function ia(e,{history:a,forecast:t}){return j(e,s=>{let i=a.x[a.x.length-1],r=a.y[a.y.length-1],c=[i,...t.x];return{data:[{x:[...c,...[...c].reverse()],y:[r,...t.upper_80,...[...t.lower_80].reverse(),r],type:"scatter",mode:"lines",fill:"toself",fillcolor:re(s.primary,.16),line:{width:0},hoverinfo:"skip"},{x:a.x,y:a.y,type:"scatter",mode:"lines",line:{color:s.ink,width:1.8},hoverinfo:"skip"},{x:c,y:[r,...t.value],type:"scatter",mode:"lines",line:{color:s.primary,width:2.2,dash:"dash"},hoverinfo:"skip"}],layout:{...W(s),height:96,margin:{l:0,r:0,t:6,b:6},xaxis:{visible:!1,fixedrange:!0},yaxis:{visible:!1,fixedrange:!0}}}},{staticPlot:!0})}var Te={};ee(Te,{attachSearch:()=>oa,render:()=>Ba,update:()=>Va});var xe=new Map,J=class extends Error{constructor(a,t){super(a),this.status=t}};function za(e){return Array.isArray(e)?e.map(a=>{let t=Array.isArray(a?.loc)?a.loc.filter(i=>i!=="body").join(" "):"",s=typeof a?.msg=="string"?a.msg:"invalid value";return t?`${t}: ${s}`:s}).join("; "):JSON.stringify(e)}async function ra(e){if(e.ok)return e.json();let a=e.statusText;try{let t=await e.json();a=typeof t.detail=="string"?t.detail:za(t.detail)}catch{}throw new J(a,e.status)}function M(e,{fresh:a=!1}={}){let t=xe.get(e);if(!a&&t)return t;let s=fetch(e,{headers:{Accept:"application/json"}}).then(ra);return xe.set(e,s),s.catch(()=>xe.delete(e)),s}function _e(e,a,t){return fetch(e,{method:"POST",headers:{"Content-Type":"application/json",Accept:"application/json"},body:JSON.stringify(a),signal:t}).then(ra)}var Oa={energy:'<path d="M13 2.5 5.5 13.5h6l-1 8 8-11.5h-6l.5-7.5Z"/>',connectivity:'<path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M8 15.5a5.6 5.6 0 0 1 8 0"/><path d="M2 9.3a14.2 14.2 0 0 1 20 0"/><circle cx="12" cy="19" r="1.4"/>',water:'<path d="M12 3c3.6 4.4 6 7.8 6 10.8a6 6 0 0 1-12 0C6 10.8 8.4 7.4 12 3Z"/><path d="M9.5 14.5a2.6 2.6 0 0 0 2.6 2.6"/>',climate:'<path d="M10 4.5a2.5 2.5 0 0 1 5 0v9.3a4.5 4.5 0 1 1-5 0Z"/><path d="M12.5 10v6"/><path d="M18.5 6h2.5M18.5 9.5h2"/>',land:'<path d="m3 7 6-2.5 6 2.5 6-2.5v12.5L15 19.5 9 17l-6 2.5Z"/><path d="M9 4.5V17M15 7v12.5"/>',risk:'<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.2 7.5 9.5 4.4-1.3 7.5-4.9 7.5-9.5V6Z"/><path d="M12 8.5v4.5"/><circle cx="12" cy="16" r=".6"/>',socioeconomic:'<circle cx="9" cy="8" r="3.2"/><path d="M3 19.5c.6-3.4 3-5.5 6-5.5s5.4 2.1 6 5.5"/><path d="M16 5.3a3.2 3.2 0 0 1 0 5.4M17.6 14.4c1.8.7 3 2.5 3.4 5.1"/>',environmental:'<path d="M5 19c0-8 5-13.5 15-14-.4 9.5-6 14.5-13 14"/><path d="M5 19c3-4.5 6-7 9.5-8.5"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',arrow:'<path d="M4.5 12h14.5"/><path d="m13.5 6.5 5.5 5.5-5.5 5.5"/>',chevron:'<path d="m6 9 6 6 6-6"/>',reset:'<path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4.5v4h4"/>',pin:'<path d="M12 21s-6.5-6.2-6.5-11.2a6.5 6.5 0 0 1 13 0C18.5 14.8 12 21 12 21Z"/><circle cx="12" cy="9.8" r="2.3"/>',server:'<rect x="4" y="3.5" width="16" height="7" rx="1.6"/><rect x="4" y="13.5" width="16" height="7" rx="1.6"/><path d="M8 7h.01M8 17h.01M12 7h5M12 17h5"/>'};function w(e,a=""){return`<svg class="${a}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${Oa[e]||""}</svg>`}var Me=null;function qa(){return Me??(Me=fetch("/api/geo/municipalities").then(e=>{if(!e.ok)throw new Error("The municipal boundaries could not be loaded.");return e.json()})),Me}var Ee=null;async function Ce(){if(!Ee){let e=await M("/api/municipalities");Ee=new Map(e.map(a=>[a.code,a]))}return Ee}var q={west:-13.3,east:4.6,south:34,north:44};function oe(e){let a=e*Math.PI/180;return Math.log(Math.tan(Math.PI/4+a/2))}function Pa(e,a){let t=Math.log2(e*360/(512*(q.east-q.west))),s=Math.log2(a*2*Math.PI/(512*(oe(q.north)-oe(q.south)))),i=(oe(q.north)+oe(q.south))/2,r=(2*Math.atan(Math.exp(i))-Math.PI/2)*(180/Math.PI);return{center:{lon:(q.west+q.east)/2,lat:r},zoom:Math.min(t,s)-.08}}function Ra(e,a){let t=e.features.find(n=>n.id===a);if(!t)return null;let s=1/0,i=-1/0,r=1/0,c=-1/0;for(let n of t.geometry.coordinates)for(let[d,u]of n[0])s=Math.min(s,d),i=Math.max(i,d),r=Math.min(r,u),c=Math.max(c,u);return{lon:(s+i)/2,lat:(r+c)/2}}var Se=new Map;function Fa(e){let a=`${O()}:${e}`;return Se.has(a)||Se.set(a,{id:`rackcast-${O()}`,version:8,sources:{},layers:[{id:"background",type:"background",paint:{"background-color":e}}]}),Se.get(a)}function Wa(e){return[[0,e.mapLow],[.5,e.mapMid],[1,e.mapHigh]]}function na(e,a){let t=e.filter(s=>s!=null).sort((s,i)=>s-i);return t.length?t[Math.min(t.length-1,Math.max(0,Math.round(a*(t.length-1))))]:0}function Da(e){return e.dataset.seen||!("IntersectionObserver"in window)?Promise.resolve():new Promise(a=>{let t=new IntersectionObserver(s=>{s.some(i=>i.isIntersecting)&&(t.disconnect(),e.dataset.seen="true",a())},{rootMargin:"300px 0px"});t.observe(e)})}async function U(e,{codes:a,values:t,muted:s=[],highlight:i,label:r="Viability",onSelect:c}){if(e.querySelector(".main-svg")||e.classList.add("skeleton"),await Da(e),!e.isConnected)return null;let n,d;try{[n,d]=await Promise.all([qa(),Ce()])}catch(h){return ie(e,h),null}e.classList.remove("skeleton");let u=n.rackcast?.canary_frame||[],g=na(t,.02),k=na(t,.98),m=i?Ra(n,i):null,y=h=>{let $=d.get(h);return $?[$.name,$.province]:[h,""]};return await j(e,h=>{let $=Pa(e.clientWidth||800,e.clientHeight||560),x=[];if(s.length&&x.push({type:"choroplethmap",geojson:n,featureidkey:"properties.municipality_code",locations:s,z:s.map(()=>0),colorscale:[[0,h.mapOff],[1,h.mapOff]],showscale:!1,marker:{line:{color:h.mapLine,width:.25}},customdata:s.map(y),hovertemplate:"<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Does not pass the checks<extra></extra>"}),x.push({type:"choroplethmap",geojson:n,featureidkey:"properties.municipality_code",locations:a,z:t,zmin:g,zmax:k,colorscale:Wa(h),showscale:!1,marker:{line:{color:h.mapLine,width:.25}},customdata:a.map(y),hovertemplate:`<b>%{customdata[0]}</b><br>%{customdata[1]}<br>${r} %{z:.1f}<extra></extra>`}),i&&x.push({type:"choroplethmap",geojson:n,featureidkey:"properties.municipality_code",locations:[i],z:[1],colorscale:[[0,"rgba(0,0,0,0)"],[1,"rgba(0,0,0,0)"]],showscale:!1,marker:{line:{color:h.ink,width:2.5}},hoverinfo:"skip"}),m){let[G,xa]=y(i);x.push({type:"scattermap",mode:"markers",lon:[m.lon],lat:[m.lat],marker:{size:22,color:h.ink,opacity:.25},hoverinfo:"skip"}),x.push({type:"scattermap",mode:"markers",lon:[m.lon],lat:[m.lat],marker:{size:11,color:h.accentInk},customdata:[[G,xa]],hovertemplate:"<b>%{customdata[0]}</b><br>%{customdata[1]}<extra></extra>"})}return u.length&&x.push({type:"scattermap",mode:"lines",lon:u.map(G=>G[0]),lat:u.map(G=>G[1]),line:{color:h.axis,width:1},hoverinfo:"skip"}),{data:x,layout:{paper_bgcolor:"rgba(0,0,0,0)",margin:{l:0,r:0,t:0,b:0},showlegend:!1,dragmode:"pan",hoverlabel:{bgcolor:h.surface,bordercolor:h.lineStrong,font:{family:h.font,color:h.ink,size:13}},map:{style:Fa(h.surface),center:$.center,zoom:$.zoom}}}},{},{redrawOnTheme:!0,afterRender:T,maps:!0}),{zmin:g,zmax:k};function T(h){!c||h.dataset.bound||(h.dataset.bound="true",h.on("plotly_click",$=>{let x=$.points&&$.points[0];x&&x.location&&c(x.location)}))}}var E,B=[];function Le(e){return e.normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase()}function oa(e,a,t,s="Search 8,132 municipalities"){f(e,`<div class="search">
    ${w("search")}
    <input class="input" type="search" role="combobox" aria-expanded="false" aria-controls="suggestions" aria-autocomplete="list" aria-label="Search a municipality" placeholder="${l(s)}" autocomplete="off">
    <ul class="suggestions" id="suggestions" role="listbox" aria-label="Municipalities" hidden></ul>
    <span class="visually-hidden search-status" role="status" aria-live="polite"></span>
  </div>`);let i=p("input",e),r=p("ul",e),c=a.map(m=>({...m,key:Le(`${m.name} ${m.province}`)})),n=[],d=-1,u=()=>{r.hidden=!0,i.setAttribute("aria-expanded","false"),d=-1},g=()=>{f(r,n.map((m,y)=>`<li role="option" id="option-${m.code}" data-code="${m.code}" aria-selected="${y===d}">
        <strong>${l(m.name)}</strong><span>${l(m.province)} &middot; #${m.rank}</span></li>`).join("")),n.length||f(r,'<li class="suggestions-empty" role="option" aria-disabled="true">No municipality matches this search</li>'),r.hidden=!1,i.setAttribute("aria-expanded","true"),i.setAttribute("aria-activedescendant",d>=0?`option-${n[d].code}`:"")},k=m=>{i.value="",u(),t(m)};i.addEventListener("input",()=>{let m=Le(i.value.trim());if(!m){n=[],u();return}let y=h=>{let $=Le(h.name);return $===m?0:$.startsWith(m)?1:$.split(/[\s/-]+/).some(x=>x.startsWith(m))?2:h.key.includes(m)?3:9};n=c.map(h=>({item:h,rank:y(h)})).filter(h=>h.rank<9).sort((h,$)=>h.rank-$.rank||(h.rank===1?h.item.name.length-$.item.name.length:0)||h.item.rank-$.item.rank).slice(0,8).map(h=>h.item),d=n.length?0:-1,g();let T=p(".search-status",e);T&&(T.textContent=n.length?`${n.length} suggestions`:"No municipality matches this search")}),i.addEventListener("keydown",m=>{m.key==="ArrowDown"&&n.length?(d=(d+1)%n.length,g(),m.preventDefault()):m.key==="ArrowUp"&&n.length?(d=(d-1+n.length)%n.length,g(),m.preventDefault()):m.key==="Enter"&&d>=0&&n.length?(k(n[d].code),m.preventDefault()):m.key==="Escape"&&u()}),r.addEventListener("mousedown",m=>{let y=m.target instanceof Element?m.target.closest("li[data-code]"):null;y instanceof HTMLElement&&y.dataset.code&&k(y.dataset.code)}),i.addEventListener("blur",()=>setTimeout(u,120))}function Ha(e){return e==null?"\u2013":typeof e=="boolean"?e?"Yes":"No":Number.isInteger(e)?o(e):o(e,Math.abs(e)>=100?0:Math.abs(e)>=10?1:2)}function Ua(e){return`<article class="card reveal">
    <div class="card-head card-head--center"><div class="row"><span class="domain-icon">${w(e.key)}</span><h3 class="card-title">${l(e.label)}</h3></div></div>
    <dl class="definition-list">${e.items.map(a=>`<div><dt>${l(a.label)}</dt><dd>${Ha(a.value)}</dd></div>`).join("")}</dl>
  </article>`}function ce(e,a,t=""){return`<div class="card stat kpi"><span class="stat-label">${e}</span><span class="stat-value">${a}</span>${t?`<span class="stat-note">${t}</span>`:""}</div>`}async function ca(e){let a=await M(`/api/municipalities/${encodeURIComponent(e)}`);H(),document.title="RackCast",f(p("#muni-head",E),`
    <p class="eyebrow">Municipality profile</p>
    <div class="page-head-row">
      <div class="stack stack--sm">
        <h1 class="h1">${l(a.name)}</h1>
        <div class="row"><span class="pill">${be(a.rank)} of ${o(a.total)}</span>
          <span class="muted">${l(a.province)} &middot; ${l(a.region)} &middot; INE ${l(a.code)}</span></div>
      </div>
      <div class="row">
        <a class="btn btn-primary" href="#/simulator?municipality=${a.code}">Simulate here ${w("arrow")}</a>
      </div>
    </div>`);let t=a.demand,s={x:t.history.x.map(r=>`${r}-01-01`),y:t.history.y.map(r=>r/1e3)},i=t.forecast.year?{x:t.forecast.year.map(r=>`${r}-01-01`),...Object.fromEntries(["value","lower_80","upper_80","lower_95","upper_95"].map(r=>[r,t.forecast[r].map(c=>c/1e3)]))}:null;f(p("#muni-body",E),`
    <div class="grid grid-4">
      ${ce("Viability score",`${o(a.viability,1)}<small>/100</small>`,`${be(a.rank)} most viable in Spain`)}
      ${ce("Suitability",`${o(a.suitability,1)}<small>/100</small>`,"Eight weighted domains")}
      ${ce("Market fit",`${o(a.market_fit,1)}<small>/100</small>`,"Similarity to today's data center sites")}
      ${ce("Population",o(a.population),a.data_centers?`${a.data_centers} data center${a.data_centers>1?"s":""} today`:"No data center today")}
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Score of each domain</h2><p class="caption">0 is the worst municipality in Spain, 100 the best</p></div></div>
        <div class="chart chart--domains" id="domain-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">What drives its market fit</h2><p class="caption">SHAP contributions of the market-fit model</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-1"></i>Raises it</span><span class="legend-swatch"><i class="swatch-series-2"></i>Lowers it</span></div>
        <div class="chart chart--drivers" id="shap-chart"></div>
      </div>
    </div>
    <div class="split">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Estimated electricity consumption</h2><p class="caption">REE does not publish municipal consumption: the region's demand shared by population, forecast to ${i?String(i.x[i.x.length-1]).slice(0,4):"\u2013"}</p></div></div>
        <div class="legend"><span class="legend-swatch legend-swatch--line"><i class="swatch-observed"></i>Observed</span><span class="legend-swatch legend-swatch--line"><i class="swatch-forecast"></i>Forecast</span><span class="legend-swatch"><i class="swatch-band"></i>80 % and 95 % intervals</span></div>
        <div class="chart" id="demand-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Location</h2><p class="caption">Click another municipality to open its profile</p></div></div>
        <div class="map map--short" id="locator-map" role="img" aria-label="Location of ${l(a.name)}"></div>
      </div>
    </div>
    <div class="section-head section-head--flush">
      <p class="eyebrow">Indicators</p>
      <h2 class="h2">The territory, <em>domain by domain</em></h2>
    </div>
    <div class="grid grid-4">${a.profile.map(Ua).join("")}</div>`),Xe(p("#domain-chart",E),{labels:a.domains.map(r=>r.label),values:a.domains.map(r=>r.score)}),Qe(p("#shap-chart",E),a.drivers.slice(0,8)),i&&ne(p("#demand-chart",E),{history:s,forecast:i,unit:"GWh",digits:1,height:340}),U(p("#locator-map",E),{codes:B.map(r=>r.code),values:B.map(r=>r.score),highlight:a.code,onSelect:r=>{location.hash=`#/explore/${r}`}}),E.querySelectorAll(".reveal").forEach(r=>r.classList.add("is-visible"))}async function Ba(e,a){let t=z(e),s=await M("/api/municipalities");if(await Ce(),await M(`/api/municipalities/${encodeURIComponent(a[0]||s[0].code)}`).catch(()=>{}),!!t()){E=e,B=s,f(E,`
    <section class="page-head">
      <div class="container">
        <div id="muni-head"></div>
        <div id="muni-search"></div>
      </div>
    </section>
    <section class="page-body">
      <div class="container stack stack--lg" id="muni-body"></div>
    </section>`),oa(p("#muni-search",E),B,i=>{location.hash=`#/explore/${i}`});try{await ca(a[0]||B[0].code)}catch(i){f(p("#muni-head",E),'<p class="eyebrow">Municipality profile</p><h1 class="h1">Municipality not found</h1>'),f(p("#muni-body",E),R(i))}}}async function Va(e){let a=p("#muni-body",E);a.classList.add("is-updating"),a.setAttribute("aria-busy","true");try{await ca(e[0]||B[0].code)}catch(t){f(a,R(t))}finally{a.classList.remove("is-updating"),a.removeAttribute("aria-busy")}window.scrollTo({top:0,behavior:"smooth"})}var je={};ee(je,{render:()=>Ga,update:()=>Za});var I,le,_,Ya={sarima:"Seasonal ARIMA",arima:"ARIMA",ets:"Exponential smoothing (ETS)",naive:"Naive (last value)",seasonal_naive:"Seasonal naive",drift:"Drift (average change)",mean:"Historical mean"};function de(e){return le.variables.find(a=>a.variable===e)||le.variables[0]}function la(e){let a=de(e.get("variable"));return pa({variable:a.variable,scope:e.get("scope")||"",frequency:e.get("frequency")||""})}function da(e,a){return e.scopes.find(t=>t.code===a)||e.scopes[0]}function pa(e){let a=de(e.variable),t=da(a,e.scope),s=t.frequencies.includes(e.frequency)?e.frequency:t.frequencies[0];return{variable:a.variable,scope:t.code,frequency:s}}function Ae(e){_=pa(e);let a=new URLSearchParams(_).toString();history.replaceState(null,"",`#/forecasts?${a}`),Ie(),Ne()}function Ie(){let e=de(_.variable),a=da(e,_.scope);f(p("#fc-controls",I),`
    <div class="tabs" role="tablist" aria-label="Variable">
      ${le.variables.map(s=>`<button type="button" role="tab" data-variable="${s.variable}" aria-selected="${s.variable===_.variable}">${l(s.label)}</button>`).join("")}
    </div>
    <div class="toolbar">
      <label class="field field--scope"><span class="field-label">Scope</span>
        <select class="select" id="fc-scope">${e.scopes.map(s=>`<option value="${s.code}" ${s.code===_.scope?"selected":""}>${l(s.name)}</option>`).join("")}</select></label>
      <div class="field"><span class="field-label" id="fc-frequency-label">Frequency</span>
        <div class="segmented segmented--frequency" role="group" aria-labelledby="fc-frequency-label">
          ${["year","month"].map(s=>`<button type="button" data-frequency="${s}" aria-pressed="${s===_.frequency}" ${a.frequencies.includes(s)?"":"disabled"}>${s==="year"?"Yearly":"Monthly"}</button>`).join("")}
        </div></div>
    </div>`),C("[data-variable]",I).forEach(s=>s.addEventListener("click",()=>{let i=de(s.dataset.variable);Ae({variable:i.variable,scope:i.scopes[0].code,frequency:i.scopes[0].frequencies[0]})}));let t=p("#fc-scope",I);t.addEventListener("change",()=>Ae({..._,scope:t.value})),C("[data-frequency]",I).forEach(s=>{let i=s;i.addEventListener("click",()=>{!i.disabled&&i.dataset.frequency&&Ae({..._,frequency:i.dataset.frequency})})})}async function Ne(){let e={..._},a=p("#fc-body",I);a.classList.add("is-updating"),a.setAttribute("aria-busy","true");let t;try{t=await M(`/api/forecasts/series?variable=${e.variable}&scope=${e.scope}&frequency=${e.frequency}`)}catch(u){f(a,R(u));return}finally{a.classList.remove("is-updating"),a.removeAttribute("aria-busy")}if(_.variable!==e.variable||_.scope!==e.scope||_.frequency!==e.frequency)return;H();let s=t.accuracy.find(u=>u.selected)||t.accuracy[0],i=t.forecast,r=i.value.length-1,c=t.history.y[t.history.y.length-1],n=t.frequency==="month",d=i.x.map((u,g)=>`<tr><td>${n?u.slice(0,7):u.slice(0,4)}</td><td class="right"><strong>${o(i.value[g],t.digits)}</strong></td>
      <td class="right">${o(i.lower_80[g],t.digits)}\u2013<wbr>${o(i.upper_80[g],t.digits)}</td>
      <td class="right">${o(i.lower_95[g],t.digits)}\u2013<wbr>${o(i.upper_95[g],t.digits)}</td></tr>`).join("");f(p("#fc-body",I),`
    <div class="card">
      <div class="card-head">
        <div><h2 class="card-title">${l(t.label)} &middot; ${l(t.scope_name)}</h2>
          <p class="caption">${n?"Monthly":"Yearly"} values in ${l(t.unit)}, observed and forecast to ${i.x[r].slice(0,4)}</p></div>
      </div>
      <div class="legend"><span class="legend-swatch legend-swatch--line"><i class="swatch-observed"></i>Observed</span><span class="legend-swatch legend-swatch--line"><i class="swatch-forecast"></i>Forecast (median)</span><span class="legend-swatch"><i class="swatch-band-80"></i>80 % interval</span><span class="legend-swatch"><i class="swatch-band-95"></i>95 % interval</span></div>
      <div class="chart chart--tall" id="fc-chart"></div>
    </div>
    <div class="grid grid-4">
      <div class="card stat kpi"><span class="stat-label">Last observed</span><span class="stat-value">${o(c,t.digits)}<small>${l(t.unit)}</small></span><span class="stat-note">${t.history.x[t.history.x.length-1].slice(0,n?7:4)}</span></div>
      <div class="card stat kpi"><span class="stat-label">Forecast ${i.x[r].slice(0,n?7:4)}</span><span class="stat-value">${o(i.value[r],t.digits)}<small>${l(t.unit)}</small></span><span class="stat-note">95 %: ${o(i.lower_95[r],t.digits)}\u2013${o(i.upper_95[r],t.digits)}</span></div>
      <div class="card stat kpi"><span class="stat-label">Backtest error</span><span class="stat-value">${o(s.mape_pct,2)}<small>% MAPE</small></span><span class="stat-note">${s.forecasts} forecasts checked against reality</span></div>
      <div class="card stat kpi"><span class="stat-label">Interval coverage</span><span class="stat-value">${o(s.coverage_95_pct,0)}<small>%</small></span><span class="stat-note">Actual values inside the 95 % interval</span></div>
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Selected model</h2><p class="caption">Chosen by the lowest backtest error among the candidates of its group</p></div></div>
        <dl class="definition-list">
          <div><dt>Method</dt><dd>${l(Ya[t.method]||t.method)}</dd></div>
          <div><dt>Specification</dt><dd>${l(t.specification)}</dd></div>
          <div><dt>80 % interval coverage</dt><dd>${o(s.coverage_80_pct,0)} %</dd></div>
          <div><dt>95 % interval coverage</dt><dd>${o(s.coverage_95_pct,0)} %</dd></div>
          <div><dt>Simulated paths</dt><dd>1,000</dd></div>
        </dl>
      </div>
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Backtest of every candidate</h2><p class="caption">Mean absolute percentage error on past origins (lower is better)</p></div></div>
        <div class="chart chart--short" id="fc-accuracy"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2 class="card-title" id="fc-table-title">Forecast values</h2><p class="caption">${l(t.unit)}; medians of 1,000 simulated paths with their intervals</p></div></div>
      <div class="table-wrap${n?' table-wrap--scroll" tabindex="0" role="region" aria-labelledby="fc-table-title':""}"><table class="table table--static">
        <thead><tr><th>${n?"Month":"Year"}</th><th class="right">Forecast</th><th class="right">80 % interval</th><th class="right">95 % interval</th></tr></thead>
        <tbody>${d}</tbody>
      </table></div>
    </div>`),ne(p("#fc-chart",I),{history:t.history,forecast:i,unit:t.unit,digits:t.digits,height:440,tickformat:"%Y"}),sa(p("#fc-accuracy",I),t.accuracy)}async function Ga(e,a,t){let s=z(e),i=await M("/api/forecasts");s()&&(I=e,le=i,_=la(t),f(I,`
    <section class="page-head">
      <div class="container">
        <p class="eyebrow">Ten-year forecasts</p>
        <h1 class="h1">What the next decade <em>looks like</em></h1>
        <p class="lead">Electricity demand, wholesale prices, the renewable share, the carbon intensity of each electricity system and the population, forecast with statistical models chosen by backtesting, with 80 % and 95 % intervals.</p>
      </div>
    </section>
    <section class="page-body">
      <div class="container stack stack--lg">
        <div class="stack stack--md" id="fc-controls"></div>
        <div class="stack stack--lg" id="fc-body"></div>
      </div>
    </section>`),Ie(),await Ne())}async function Za(e,a){_=la(a),Ie(),await Ne()}var ze={};ee(ze,{render:()=>at});var Ka=["air","adiabatic","evaporative","immersion"];function Ja(){let e=[{y:202,width:150,delay:250},{y:262,width:105,delay:350},{y:322,width:75,delay:450}];return`<svg viewBox="0 0 540 470" role="img" aria-label="The RackCast mark: server racks whose bars extend into forecasts">
    <path class="rack-band" d="M300 150 L530 70 L530 250 Z"/>
    <path class="rack-frame" d="M330 60H105a30 30 0 0 0-30 30v300a30 30 0 0 0 30 30h225"/>
    <rect class="rack-bar rack-bar--accent rack-delay-100" x="120" y="135" width="165" height="45" rx="15"/>
    <rect class="rack-bar rack-bar--accent rack-delay-500" x="307" y="135" width="38" height="45" rx="11"/>
    <rect class="rack-bar rack-bar--accent rack-delay-600" x="367" y="135" width="30" height="45" rx="11"/>
    <circle class="rack-dot rack-delay-750" cx="439" cy="157.5" r="26"/>
    ${e.map(a=>`<rect class="rack-bar rack-delay-${a.delay}" x="120" y="${a.y}" width="${a.width}" height="38" rx="11"/>`).join("")}
    ${e.map((a,t)=>`<path class="rack-forecast" d="M${120+a.width+22} ${a.y+19}H${470-t*40}"/>`).join("")}
    <path class="rack-forecast" d="M470 157.5 L530 110"/>
    <path class="rack-forecast" d="M470 157.5 L530 205"/>
  </svg>`}function V(e,a,t=""){return`<div class="card stat stat-card reveal">
    <span class="stat-value">${e}</span>
    <span class="stat-label">${a}</span>
    ${t?`<span class="stat-note">${t}</span>`:""}
  </div>`}function Xa(e,a){let t=o(e.last_forecast.value,e.digits);return`<a class="card forecast-card reveal" href="#/forecasts?variable=${e.variable}${e.variable==="co2_intensity_t_per_mwh"?"&scope=PEN":""}">
    <div class="card-head">
      <div>
        <h3 class="card-title">${l(e.label)}</h3>
        <p class="caption">${l(e.scope_name)} &middot; ${e.last_forecast.year} forecast</p>
      </div>
      ${w("arrow")}
    </div>
    <div class="stat">
      <span class="stat-value">${t}<small>${l(e.unit)}</small></span>
      <span class="delta">${Ue(e.last_observed.value,e.last_forecast.value)} vs ${e.last_observed.year}</span>
    </div>
    <div class="sparkline" id="spark-${a}" aria-hidden="true"></div>
    <p class="caption">95 % interval: ${o(e.last_forecast.lower_95,e.digits)}\u2013${o(e.last_forecast.upper_95,e.digits)} ${l(e.unit)}</p>
  </a>`}function Qa(e){return`<li><a class="rank-item" href="#/explore/${e.code}">
    <span class="rank-number">${String(e.rank).padStart(2,"0")}</span>
    <span class="rank-name"><strong>${l(e.name)}</strong><span>${l(e.province)}${e.data_centers?` &middot; ${e.data_centers} data center${e.data_centers>1?"s":""} today`:""}</span></span>
    <span class="meter"><meter min="0" max="100" value="${e.score}" aria-label="Viability score out of 100">${o(e.score,1)}</meter><span>${o(e.score,1)}</span></span>
  </a></li>`}function et(e){return`<article class="card domain-card reveal">
    <div class="card-head"><span class="domain-icon">${w(e.key)}</span><span class="pill">${e.weight} % weight</span></div>
    <h3 class="h3">${l(e.label)}</h3>
    <p>${l(e.description)}</p>
  </article>`}async function at(e){let a=z(e),t=await M("/api/overview");if(!a())return;let s=t.figures;f(e,`
  <section class="hero" aria-labelledby="hero-title">
    <div class="container">
      <div class="hero-grid">
        <div class="hero-copy">
          <p class="eyebrow">Forecast your footprint</p>
          <h1 class="display" id="hero-title">Find where Spain&rsquo;s next <em>data center</em> belongs.</h1>
          <p class="hero-meta"><span>${o(s.municipalities)} municipalities</span><i aria-hidden="true"></i><span>Forecasts to ${t.headlines[0].last_forecast.year}</span></p>
          <p class="lead">RackCast scores every Spanish municipality on energy, connectivity, water, climate, land, natural risk, socioeconomics and the environment, then simulates what your data center would mean for each of them over its whole life.</p>
          <div class="hero-box" role="group" aria-label="Today at a glance">
            <div><strong>${l(t.best.name)}</strong><span>Most viable today &middot; ${o(t.best.score,1)}/100</span></div>
            <div><strong>${o(s.feasible_default)}</strong><span>Sites that fit 20 MW IT</span></div>
            <div><strong>${o(s.data_centers)}</strong><span>Data centers in Spain today</span></div>
          </div>
          <div class="actions">
            <a class="btn btn-primary" href="#/simulator">Run a simulation ${w("arrow")}</a>
            <a class="btn btn-outline" href="#/explore">Explore municipalities</a>
          </div>
        </div>
        <div class="hero-visual">${Ja()}</div>
      </div>
      <form class="configurator" id="configurator" aria-label="Size your data center">
        <div class="configurator-title"><strong>Size your data center</strong><span>All ${o(s.municipalities)} municipalities re-ranked in a tenth of a second.</span></div>
        <label class="field"><span class="field-label">IT power</span>
          <span class="input-unit"><input class="input" name="it_power_mw" type="number" min="0.5" max="1000" step="0.5" value="20" required><span>MW</span></span></label>
        <label class="field"><span class="field-label">Cooling</span>
          <select class="select" name="cooling_type">${Ka.map(r=>`<option value="${r}" ${r==="adiabatic"?"selected":""}>${r.charAt(0).toUpperCase()+r.slice(1)}</option>`).join("")}</select></label>
        <label class="field"><span class="field-label">Renewable energy</span>
          <span class="input-unit"><input class="input" name="renewable_required_pct" type="number" min="0" max="100" step="5" value="50" required><span>%</span></span></label>
        <button class="btn btn-primary" type="submit">Simulate ${w("arrow")}</button>
      </form>
    </div>
  </section>

  <section class="section section--alt" aria-labelledby="figures-title">
    <div class="container">
      <div class="section-head section-head--center">
        <p class="eyebrow">RackCast in numbers</p>
        <h2 class="h2" id="figures-title">Open data, turned into a <em>siting decision</em></h2>
        <p class="lead">Public sources on the grid, water, climate, land, hazards, people and the environment, cleaned, validated and joined in one Data Warehouse.</p>
      </div>
      <div class="figure-grid">
        ${V(o(s.municipalities),"Municipalities scored","Every municipality in Spain")}
        ${V(o(s.pipelines),"Open-data pipelines","Downloaded, cleaned and validated")}
        ${V(o(s.indicators),"Territorial indicators","In eight domains")}
        ${V(o(s.municipalities_with_data_centers),"Municipalities with a data center",`${o(s.data_centers)} facilities today (PeeringDB)`)}
        ${V(o(s.feasible_default),"Sites that fit 20 MW IT","Grid, water and latency checks")}
        ${V(o(s.forecasts),"Ten-year forecasts","Demand, price, emissions, population")}
      </div>
    </div>
  </section>

  <section class="section" aria-labelledby="map-title">
    <div class="container">
      <div class="section-head">
        <p class="eyebrow">Viability map</p>
        <h2 class="h2" id="map-title">Where a data center fits <em>today</em></h2>
        <p class="lead">Seventy per cent suitability, scored indicator by indicator, and thirty per cent market fit, learned from the municipalities that already host one.</p>
      </div>
      <div class="split">
        <div class="card reveal">
          <div class="card-head">
            <div><h3 class="card-title">Viability score of every municipality</h3><p class="caption">Click a municipality to open its profile. The Canary Islands are shown in the inset.</p></div>
          </div>
          <div class="map" id="overview-map" role="img" aria-label="Map of the viability score of every Spanish municipality"></div>
          <div class="legend"><span class="legend-ramp">Lower<i></i>Higher viability</span></div>
        </div>
        <div class="card reveal">
          <div class="card-head">
            <div><h3 class="card-title">The ten most viable municipalities</h3><p class="caption">Viability score out of 100</p></div>
          </div>
          <ol class="rank-list">${t.top.map(Qa).join("")}</ol>
          <a class="btn btn-outline btn-block" href="#/explore">Explore every municipality ${w("arrow")}</a>
        </div>
      </div>
    </div>
  </section>

  <section class="section section--alt" aria-labelledby="outlook-title">
    <div class="container">
      <div class="section-head section-head--split">
        <div class="stack">
          <p class="eyebrow">Outlook to ${t.headlines[0].last_forecast.year}</p>
          <h2 class="h2" id="outlook-title">The next <em>ten years</em></h2>
        </div>
        <a class="btn btn-outline" href="#/forecasts">All forecasts ${w("arrow")}</a>
      </div>
      <div class="grid grid-4">${t.headlines.map(Xa).join("")}</div>
    </div>
  </section>

  <section class="section" aria-labelledby="domains-title">
    <div class="container">
      <div class="section-head section-head--center">
        <p class="eyebrow">Methodology</p>
        <h2 class="h2" id="domains-title">Eight domains, <em>one score</em></h2>
        <p class="lead">Viability = ${Math.round(t.blend.suitability*100)} % suitability + ${Math.round(t.blend.market_fit*100)} % market fit. Suitability weighs eight domains; you can re-weigh them in the simulator.</p>
      </div>
      <div class="grid grid-4">${t.domains.map(et).join("")}</div>
    </div>
  </section>

  <section class="cta-band" data-theme-invert aria-labelledby="cta-title">
    <div class="container">
      <p class="eyebrow">Scenario simulator</p>
      <h2 class="h2" id="cta-title">Size it. Place it. <em>Forecast it.</em></h2>
      <p class="lead">Describe your data center and see where it fits, what it takes from the territory and what it costs over its whole life.</p>
      <a class="btn btn-primary" href="#/simulator">Open the simulator ${w("arrow")}</a>
    </div>
  </section>`),p("#configurator",e).addEventListener("submit",r=>{r.preventDefault();let c=new FormData(r.currentTarget),n=new URLSearchParams([...c.entries()]).toString();location.hash=`#/simulator?${n}`}),t.headlines.forEach((r,c)=>ia(p(`#spark-${c}`,e),r));let i=await M("/api/municipalities");a()&&U(p("#overview-map",e),{codes:i.map(r=>r.code),values:i.map(r=>r.score),highlight:t.best.code,onSelect:r=>{location.hash=`#/explore/${r}`}})}var We={};ee(We,{leave:()=>vt,render:()=>ft});var b,L,v,he=null,tt={enough:"good",low:"good",limited:"warning",medium:"warning",insufficient:"critical",high:"critical"};function S(e,a=Be(e)){return`<span class="chip chip--${tt[e]||e||"warning"}">${l(a)}</span>`}function ua(e,a){return`${o(e)} ${a}${e===1?"":"s"}`}function va(e){let a=e.defaults;return{center:{...a.center},assumptions:Object.fromEntries(e.assumptions.map(t=>[t.name,a.assumptions[t.name]])),weights:{...a.weights},suitability_weight:a.suitability_weight,start_year:a.start_year,exclude_high_regulatory_risk:a.exclude_high_regulatory_risk,municipality:null}}var Pe=new Map;function Re(e){let a=Number(e.min),t=Number(e.max);Pe.set(e.id,(Number(e.value)-a)/(t-a)*100);let s=document.getElementById("range-fills");s||(s=document.createElement("style"),s.id="range-fills",document.head.append(s)),s.textContent=[...Pe].map(([i,r])=>`#${CSS.escape(i)}{--fill:${r.toFixed(2)}%}`).join(`
`)}function ga(e,a){if(a==null)return"Auto";let t=e.step??1,s=t<.1?2:t<1?1:0;return A(e.percent?Number(a)*100:Number(a),e.percent?0:s,e.unit)}function ba(e,a,t){let s=`${t}-${e.name}`,i=`data-scope="${t}" data-name="${e.name}"`;if(e.control==="segmented")return`<div class="field"><span class="field-label" id="${s}-label">${l(e.label)}</span>
      <div class="segmented" role="group" aria-labelledby="${s}-label">${(e.options||[]).map(c=>`<button type="button" ${i} data-value="${c}" aria-pressed="${c===a}">${l(c)}</button>`).join("")}</div></div>`;if(e.control==="switch")return`<label class="switch"><span>${l(e.label)}</span><input type="checkbox" role="switch" ${i} ${a?"checked":""}></label>`;if(e.control==="range"){let c=e.percent?Math.round(Number(a)*100):Number(a),n=Number(e.range_max||e.max),d=e.range_max?`<span class="input-unit"><input class="input" type="number" id="${s}-number" ${i} data-kind="number" min="${e.min}" max="${e.max}" step="${e.step}" value="${c}" aria-label="${l(e.label)} (${l(e.unit)})"><span>${l(e.unit)}</span></span>`:"";return`<div class="field">
      <div class="field-label"><label for="${s}">${l(e.label)}</label>${e.range_max?"":`<output id="${s}-out" for="${s}">${ga(e,a)}</output>`}</div>
      ${d}
      <input class="range" type="range" id="${s}" ${i} data-kind="range" min="${e.min}" max="${n}" step="${e.step}" value="${Math.min(c,n)}">
    </div>`}let r=e.optional;return`<div class="field">
    <label class="field-label" for="${s}">${l(e.label)}</label>
    <span class="input-unit"><input class="input" type="number" id="${s}" ${i} data-kind="number" min="${e.min}" max="${e.max}" step="${e.step}"
      value="${a??""}" ${r?'placeholder="Auto"':"required"}><span>${l(e.unit||"")}</span></span>
    ${r?`<span class="field-hint">${l(e.hint||"Leave empty to derive it")}</span>`:""}
  </div>`}function Oe(e,a,t,s=!1){return`<details class="sim-group" ${s?"open":""} data-group="${e}">
    <summary>${l(a)}${w("chevron")}</summary>
    <div class="sim-group-body">${t}</div>
  </details>`}function st(){let e=L.domains.map(t=>{let s=v.weights[t.key];return`<div class="field"><div class="field-label"><label for="w-${t.key}">${l(t.label)}</label><output id="w-${t.key}-out" for="w-${t.key}">${s}</output></div>
        <input class="range" type="range" id="w-${t.key}" data-scope="weights" data-name="${t.key}" data-kind="range" min="0" max="50" step="1" value="${s}"></div>`}).join(""),a=Math.round(v.suitability_weight*100);return`${e}
    <div class="field"><div class="field-label"><label for="blend">Suitability vs market fit</label><output id="blend-out" for="blend">${a} / ${100-a}</output></div>
      <input class="range" type="range" id="blend" data-scope="root" data-name="suitability_weight" data-kind="range" min="0" max="100" step="5" value="${a}"></div>
    <label class="switch"><span>Exclude a high regulatory or environmental risk</span><input type="checkbox" role="switch" data-scope="root" data-name="exclude_high_regulatory_risk" ${v.exclude_high_regulatory_risk?"checked":""}></label>`}function it(){let[e,a]=L.start_years;return`${L.assumptions.map(t=>ba(t,v.assumptions[t.name],"assumptions")).join("")}
    <div class="field"><div class="field-label"><label for="start-year">First year of operation</label><output id="start-year-out" for="start-year">${v.start_year}</output></div>
      <input class="range" type="range" id="start-year" data-scope="root" data-name="start_year" data-kind="range" min="${e}" max="${a}" step="1" value="${v.start_year}"></div>
    <p class="caption">Water use by cooling type, solar and wind yields, the electricity tax and the jobs per MW keep their documented defaults.</p>`}function ya(){let e=L.groups.map((a,t)=>Oe(a.key,a.label,a.fields.map(s=>ba(s,v.center[s.name],"center")).join(""),t<2)).join("");f(p("#sim-form",b),`${e}${Oe("weights","Ranking weights",st())}${Oe("assumptions","Assumptions",it())}`),C(".range",b).forEach(a=>Re(a))}function $a(e,a){return e==="center"?L.groups.flatMap(t=>t.fields).find(t=>t.name===a):e==="assumptions"?L.assumptions.find(t=>t.name===a):null}function rt(e){let{scope:a,name:t,kind:s}=e.dataset,i=$a(a,t);if(e.type==="checkbox")return e.checked;if(e.value==="")return null;let r=Number(e.value);return a==="root"&&t==="suitability_weight"&&(r/=100),i&&i.percent&&(r/=100),s==="number"&&i&&!i.optional&&Number.isNaN(r)?null:r}function ha(e,a,t){e==="center"?v.center[a]=t:e==="assumptions"?v.assumptions[a]=t:e==="weights"?v.weights[a]=t:a==="suitability_weight"||a==="start_year"?v[a]=Number(t):a==="exclude_high_regulatory_risk"&&(v[a]=!!t)}function nt(e,a){let{scope:t,name:s,kind:i}=e.dataset,r=$a(t,s),c=r&&r.percent?Math.round(Number(a)*100):a;C(`[data-scope="${t}"][data-name="${s}"]`,b).forEach(d=>{let u=d;u!==e&&(u.dataset.kind==="range"?(u.value=String(Math.min(Number(c),Number(u.max))),Re(u)):u.dataset.kind==="number"&&(u.value=c===null?"":String(c)))}),i==="range"&&Re(e);let n=b.querySelector(`#${e.id}-out`);n&&(s==="suitability_weight"?n.textContent=`${Math.round(Number(a)*100)} / ${100-Math.round(Number(a)*100)}`:n.textContent=r?ga(r,a):String(a))}function ot(){let e=p("#sim-form",b);e.addEventListener("input",a=>{let t=a.target;if(!(t instanceof HTMLInputElement)||!t.dataset.name)return;let s=rt(t);ha(t.dataset.scope||"",t.dataset.name,s),nt(t,s),ma()}),e.addEventListener("click",a=>{let t=a.target instanceof Element?a.target.closest("button[data-value]"):null;if(!(t instanceof HTMLButtonElement))return;let{scope:s="",name:i="",value:r=""}=t.dataset;C(`button[data-name="${i}"]`,e).forEach(c=>c.setAttribute("aria-pressed",String(c===t))),ha(s,i,r),ma()}),p("#sim-reset",b).addEventListener("click",()=>{let a=v.municipality;v=va(L),v.municipality=a,ya(),me()})}function qe(e,a){let t=p("#sim-status",b);t.dataset.state=e,p("span",t).textContent=a}function wa(){return{center:Object.fromEntries(Object.entries(v.center).filter(([,a])=>a!==null&&a!=="")),assumptions:v.assumptions,weights:v.weights,suitability_weight:v.suitability_weight,start_year:v.start_year,exclude_high_regulatory_risk:v.exclude_high_regulatory_risk,municipality:v.municipality,top:25}}async function me(e=null){he?.abort(),he=new AbortController,qe("busy","Updating");try{let a=e||await _e("/api/simulate",wa(),he.signal);p("#sim-error",b).classList.remove("is-visible"),qe("ready","Up to date"),ht(a)}catch(a){if(a instanceof Error&&a.name==="AbortError")return;qe("error","Check the inputs");let t=p("#sim-error",b);t.textContent=a instanceof J?`Check the inputs: ${ct(a.message)}.`:"The simulation could not run. Is the server still running?",t.classList.add("is-visible")}}var ma=De(me,280);function ct(e){let a=[...L.groups.flatMap(s=>s.fields),...L.assumptions],t=Object.fromEntries(a.map(s=>[s.name,s.label]));return t.pue="PUE",e.replace(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b|\bpue\b/g,s=>t[s]||s.replace(/_/g," "))}function Fe(e){v.municipality=e,me()}function pe(e,a,t=""){return`<div class="card stat kpi"><span class="stat-label">${e}</span><span class="stat-value">${a}</span>${t?`<span class="stat-note">${t}</span>`:""}</div>`}function X(e,a,t){return`<div class="stat"><span class="stat-label">${e}</span><span class="stat-value">${a}</span><span class="stat-note">${t}</span></div>`}function lt(e){return e.ranking.map(a=>`<tr data-code="${a.code}" aria-selected="${a.code===e.selected.code}" tabindex="0">
      <td class="num"><strong>${a.recommended_rank}</strong></td>
      <td><span class="table-name"><strong>${l(a.name)}</strong><span>${l(a.province)}</span></span></td>
      <td><span class="meter meter--table"><meter min="0" max="100" value="${a.viability_score}" aria-label="Viability score out of 100">${o(a.viability_score,1)}</meter><span>${o(a.viability_score,1)}</span></span></td>
      <td>${S(a.grid_status)}</td>
      <td>${S(a.water_risk)}</td>
      <td>${S(a.regulatory_risk)}</td>
      <td class="right num col-optional">${o(a.latency_ms,1)} ms</td>
      <td class="right num col-optional">${o(a.energy_share_of_municipal_pct,1)} %</td>
    </tr>`).join("")}function dt(e){return e.ranking.map(a=>`<li><button type="button" class="rank-card" data-code="${a.code}" aria-current="${a.code===e.selected.code}">
      <span class="rank-card-head"><span class="rank-card-rank num">${a.recommended_rank}</span>
        <span class="table-name"><strong>${l(a.name)}</strong><span>${l(a.province)}</span></span></span>
      <span class="rank-card-score"><span>Viability</span><span class="meter"><meter min="0" max="100" value="${a.viability_score}" aria-label="Viability score out of 100">${o(a.viability_score,1)}</meter><span>${o(a.viability_score,1)}</span></span></span>
      <span class="rank-card-checks"><span>Grid ${S(a.grid_status)}</span><span>Water ${S(a.water_risk)}</span><span>Regulatory ${S(a.regulatory_risk)}</span></span>
      <span class="rank-card-meta num">${o(a.latency_ms,1)} ms latency &middot; ${o(a.energy_share_of_municipal_pct,1)} % of the local electricity</span>
    </button></li>`).join("")}function ue(e,a,t){return`<div class="card stat check-card"><span class="stat-label">${e}</span><span>${a}</span><span class="stat-note">${t}</span></div>`}var pt={good:"Within range",warning:"Check",critical:"Out of range"};function ut(e){return`<div class="card-head"><div><h2 class="card-title">Design checks</h2><p class="caption">Racks, servers, rooms, tier, storage and computing, checked before any location</p></div></div>
    <div class="design-list">${e.map(t=>`<div class="design-row">
      <span class="design-label">${l(t.label)}</span>
      <span class="design-value num">${t.value===null?"\u2013":A(t.value,Number.isInteger(t.value)||t.value>=100?0:t.value>=10?1:2,t.unit)}</span>
      ${t.status==="info"?'<span class="design-chip-placeholder" aria-hidden="true"></span>':S(t.status,pt[t.status])}
      <span class="design-note">${l(t.note)}</span>
    </div>`).join("")}</div>`}function P(e,a){return`<div class="stat"><span class="stat-label">${e}</span><span class="stat-value stat-value--md">${a}</span></div>`}function ht(e){let a=e.balance,t=e.selected,s=t.row,i=t.summary,r=t.outlook.year.length,c=e.assumptions;f(p("#sim-kpis",b),[X("Consumption",ae(a.energy_mwh),"Per year"),X("Peak power",A(a.peak_mw,1,"MW"),"IT power \xD7 PUE"),X("From the grid",ae(a.grid_energy_mwh),a.own_generation_mwh?`${ae(a.own_generation_mwh)} on site`:"No own generation"),X("Water",A(a.water_m3/1e3,1,"k m\xB3"),`Per year, WUE ${o(a.wue_l_per_kwh,2)}`),X("Investment",N(a.investment_eur),`${N(a.revenue_eur)} rent a year`)].join("")),f(p("#sim-design",b),ut(e.design)),f(p("#sim-feasible",b),`<strong>${o(e.feasible)}</strong> of ${o(e.total)} municipalities pass the checks: enough grid capacity within 25 km, a round-trip latency within the maximum and no high water risk${v.exclude_high_regulatory_risk?", and no high regulatory risk":""}.`);let n=document.activeElement,d=n instanceof HTMLElement&&n.dataset.code&&n.closest("#sim-ranking")?`${n.tagName.toLowerCase()}[data-code="${n.dataset.code}"]`:null;f(p("#sim-table tbody",b),lt(e)),f(p("#sim-cards",b),dt(e));let u=d?b.querySelector(`#sim-ranking ${d}`):null;u instanceof HTMLElement&&u.focus({preventScroll:!0});let g=[],k=[],m=[];e.map.codes.forEach((y,T)=>{e.map.feasible[T]?(g.push(y),k.push(e.map.score[T])):m.push(y)}),U(p("#sim-map",b),{codes:g,values:k,muted:m,highlight:t.code,onSelect:Fe}),f(p("#sim-selected",b),`
    <div class="selected-head">
      <div class="stack stack--sm">
        <p class="eyebrow">Impact at</p>
        <h2 class="h2">${l(t.name)}</h2>
        <div class="row"><span class="pill">${s.feasible?"Passes the checks":"Fails a check"}</span><span class="muted">${l(t.province)} &middot; ${l(t.region)} &middot; ${l(fa(i.electricity_system))}</span></div>
      </div>
      <a class="btn btn-outline" href="#/explore/${t.code}">Municipality profile ${w("arrow")}</a>
    </div>
    <div class="grid grid-4" id="sim-checks">
      ${ue("Grid connection",S(s.grid_status),`${o(s.grid_capacity_mw)} MW usual connection within 25 km, for a ${o(a.peak_mw,1)} MW peak; ${s.dual_feed?"two independent feeds possible":"a single feed only"}`)}
      ${ue("Water risk",S(s.water_risk),`${o(s.water_share_of_municipal_use_pct,1)} % of the municipal water use; ${ua(s.water_risk_points,"risk point")}`)}
      ${ue("Regulatory risk",S(s.regulatory_risk),`${ua(s.regulatory_risk_points,"risk point")} from protected areas, floods and earthquakes`)}
      ${ue("Connectivity",s.latency_ok?S("good","Within reach"):S("critical","Too far"),`${o(s.latency_ms,1)} ms round trip to a major hub; ${s.operators_ok?"enough":"fewer than required"} network operators within 50 km`)}
    </div>
    <div class="grid grid-4" id="sim-money">
      ${pe("Municipal electricity",A(s.energy_share_of_municipal_pct,1,"%"),`${o(s.energy_share_of_region_pct,2)} % of the region's demand`)}
      ${pe("Operating cost, first year",N(t.outlook.operating_cost_eur[0]),`${N(i.operating_cost_total_eur)} over ${r} years`)}
      ${pe("Return on investment",A(i.roi_pct,1,"%"),i.payback_year?`Paid back in ${i.payback_year}`:"Not paid back in its life")}
      ${pe("Net present value",N(i.npv_eur),`At a ${o(c.discount_rate_pct,1)} % discount rate`)}
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h3 class="card-title">Operating cost and revenue</h3><p class="caption">Million EUR per year, with the 80 % range of the electricity price forecast</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-2"></i>Operating cost</span><span class="legend-swatch"><i class="swatch-series-1"></i>Revenue</span></div>
        <div class="chart" id="cost-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h3 class="card-title">Emissions</h3><p class="caption">t CO2-eq per year from the forecast carbon intensity of the ${l(fa(i.electricity_system).toLowerCase())}</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-2"></i>Carbon footprint (after renewable purchases)</span><span class="legend-swatch"><i class="swatch-series-1"></i>Indirect emissions (all grid energy)</span></div>
        <div class="chart" id="emissions-chart"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-head"><div><h3 class="card-title">Territorial impact</h3><p class="caption">Jobs, investment, land, water and carbon over the data center's life</p></div></div>
      <div class="grid grid-4">
        ${P("Direct jobs",o(s.direct_jobs))}
        ${P("Indirect and induced jobs",o(s.indirect_jobs))}
        ${P("Jobs per 1,000 inhabitants",o(s.jobs_per_1000_inhabitants,1))}
        ${P("Induced investment",N(s.induced_investment_eur))}
        ${P("Local spending vs municipal income",A(s.local_spending_share_of_income_pct,2,"%"))}
        ${P("Vacant urban land used",A(s.land_share_of_vacant_pct,1,"%"))}
        ${P("Land at cadastral value",N(s.land_cost_eur))}
        ${P(`Carbon footprint, ${r} years`,A(i.carbon_footprint_total_t,0,"t"))}
      </div>
      <p class="caption" id="sim-impact-note">Indirect jobs from ${o(c.local_jobs_per_mw,2)} local jobs per MW; induced investment ${o(c.local_spending_share*100)} % of the investment; electricity cost = grid energy \xD7 (forecast price + ${o(c.access_toll_eur_mwh)} EUR/MWh tolls) \xD7 (1 + ${o(c.electricity_tax_pct,2)} % electricity tax); IP transit ${N(a.network_cost_eur)} a year for a ${o(Number(v.center.traffic_peak_gbps))} Gbps peak (${o(a.data_transferred_pb,0)} PB a year at the average traffic). Years after the forecast horizon keep its last value.</p>
    </div>`),aa(p("#cost-chart",b),t.outlook),ta(p("#emissions-chart",b),t.outlook)}var mt={PEN:"Peninsular system","04":"Balearic system","05":"Canary system",18:"Ceuta system",19:"Melilla system"};function fa(e){return mt[e]||e}async function ft(e,a,t){let s=z(e),i=await M("/api/simulator/schema");if(!s())return;b=e,L=i,v=va(L);for(let[c,n]of t.entries())c==="municipality"?v.municipality=n:c in v.center&&(v.center[c]=Number.isNaN(Number(n))?n:Number(n));let r=null;try{r=await _e("/api/simulate",wa())}catch{}s()&&(f(b,`
    <section class="page-head">
      <div class="container">
        <p class="eyebrow">Scenario simulator</p>
        <div class="page-head-row">
          <h1 class="h1">Size it. Place it. <em>Forecast it.</em></h1>
        </div>
        <p class="lead">Describe your data center. All 8,132 municipalities are re-evaluated at once against the grid, water, risk and connectivity checks, with ten-year costs and emissions from the forecasts.</p>
      </div>
    </section>
    <section class="page-body">
      <div class="container sim-layout">
        <aside class="card sim-panel" aria-label="Data center inputs">
          <div class="sim-panel-head">
            <div class="stack stack--xs"><h2 class="card-title">Your data center</h2>
              <span class="sim-status" id="sim-status" data-state="busy" role="status"><i></i><span>Updating</span></span></div>
            <button class="btn btn-outline btn-sm" type="button" id="sim-reset">${w("reset")} Reset</button>
          </div>
          <div class="sim-panel-body" id="sim-form" role="group" aria-label="Data center inputs"></div>
        </aside>
        <div class="sim-results">
          <div class="error-box" id="sim-error" role="alert"></div>
          <div class="card kpi-strip" id="sim-kpis" role="group" aria-label="Your data center in figures"></div>
          <div class="card" id="sim-design"></div>
          <div class="card">
            <div class="card-head"><div><h2 class="card-title">Where it fits</h2><p class="caption" id="sim-feasible"></p></div></div>
            <div class="map" id="sim-map" role="img" aria-label="Map of the municipalities that pass the checks"></div>
            <div class="legend"><span class="legend-ramp">Lower<i></i>Higher viability</span><span class="legend-swatch"><i></i>Fails a check</span><span class="caption">Click a municipality to see its impact.</span></div>
          </div>
          <div class="card" id="sim-ranking">
            <div class="card-head"><div><h2 class="card-title" id="sim-ranking-title">Recommended municipalities</h2><p class="caption">The 25 best municipalities that pass the checks, by re-weighted viability</p></div></div>
            <div class="table-wrap ranking-table"><table class="table table--compact" id="sim-table" aria-labelledby="sim-ranking-title">
              <thead><tr><th>#</th><th>Municipality</th><th>Viability</th><th>Grid</th><th>Water</th><th>Regulatory</th><th class="right col-optional">Latency</th><th class="right col-optional">Local electricity</th></tr></thead>
              <tbody></tbody>
            </table></div>
            <ol class="rank-cards" id="sim-cards" aria-labelledby="sim-ranking-title"></ol>
          </div>
          <div class="stack stack--lg" id="sim-selected"></div>
        </div>
      </div>
    </section>`),ya(),ot(),p("#sim-ranking",b).addEventListener("click",c=>{let n=c.target instanceof Element?c.target.closest("[data-code]"):null;n instanceof HTMLElement&&n.dataset.code&&Fe(n.dataset.code)}),p("#sim-table",b).addEventListener("keydown",c=>{let n=c.target instanceof Element?c.target.closest("tr[data-code]"):null;n instanceof HTMLElement&&n.dataset.code&&(c.key==="Enter"||c.key===" ")&&(c.preventDefault(),Fe(n.dataset.code))}),await me(r))}function vt(){he?.abort(),Pe.clear(),document.getElementById("range-fills")?.remove()}var ve={overview:ze,explore:Te,simulator:We,forecasts:je},D=p("#main"),Y=null,fe=0;function gt(e=location.hash){let[a,t=""]=e.replace(/^#\/?/,"").split("?"),[s,...i]=a.split("/").filter(Boolean);return{page:ve[s]?s:"overview",params:i,query:new URLSearchParams(t)}}function bt(e){C(".nav a").forEach(a=>{a.dataset.route===e?a.setAttribute("aria-current","page"):a.removeAttribute("aria-current")})}function Q(){p("#nav").classList.remove("is-open");let e=p("#menu-toggle");e.setAttribute("aria-expanded","false"),e.setAttribute("aria-label","Open the menu")}var yt=`<div class="page-loading" role="status" aria-live="polite">
  <section class="page-head"><div class="container">
    <div class="skeleton skeleton--eyebrow"></div>
    <div class="skeleton skeleton--title"></div>
    <div class="skeleton skeleton--lead"></div>
  </div></section>
  <section class="page-body"><div class="container grid grid-3">
    <div class="skeleton skeleton--card"></div><div class="skeleton skeleton--card"></div><div class="skeleton skeleton--card"></div>
  </div></section>
  <span class="visually-hidden">Loading</span>
</div>`;async function ka(){let{page:e,params:a,query:t}=gt(),s=++fe,i=Y&&Y.name===e?ve[e].update:void 0;if(i){i(a,t);return}Y&&ve[Y.name].leave?.(),H(),Q(),bt(e),Y={name:e},f(D,yt),D.dataset.view=String(s),D.setAttribute("aria-busy","true"),window.scrollTo({top:0,behavior:"instant"});try{if(await ve[e].render(D,a,t),s!==fe)return;Ke(),He(D)}catch(r){if(s!==fe)return;console.error(r),f(D,R(r)),Y=null}finally{s===fe&&D.removeAttribute("aria-busy")}}document.addEventListener("click",e=>{let a=e.target instanceof Element?e.target.closest('a[href^="#/"]'):null;if(!a||e.defaultPrevented||e.metaKey||e.ctrlKey||e.shiftKey)return;let t=a.getAttribute("href"),s=location.hash||"#/";(t===s||t==="#/"&&s==="#")&&(e.preventDefault(),Q(),window.scrollTo({top:0,behavior:"smooth"}))});function $t(){let e=p("#menu-toggle");e.addEventListener("click",()=>{let a=!p("#nav").classList.contains("is-open");p("#nav").classList.toggle("is-open",a),e.setAttribute("aria-expanded",String(a)),e.setAttribute("aria-label",a?"Close the menu":"Open the menu")}),C(".nav a").forEach(a=>a.addEventListener("click",Q)),document.addEventListener("keydown",a=>{a.key==="Escape"&&p("#nav").classList.contains("is-open")&&(Q(),e.focus())}),document.addEventListener("click",a=>{let t=a.target instanceof Element&&a.target.closest("#nav, #menu-toggle");p("#nav").classList.contains("is-open")&&!t&&Q()})}Ze();$t();window.addEventListener("hashchange",ka);ka();export{gt as parseHash};
//# sourceMappingURL=app-SHZXACEI.js.map
