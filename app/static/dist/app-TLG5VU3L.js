var _t=Object.defineProperty;var ee=(e,t)=>{for(var a in t)_t(e,a,{get:t[a],enumerable:!0})};var Mt={"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"};function l(e){return String(e??"").replace(/[&<>"']/g,t=>Mt[t])}function f(e,t){e.innerHTML=String(t).replace(/[ \t]+$/gm,"").replace(/\n{2,}/g,`
`)}function p(e,t=document){return t.querySelector(e)}function C(e,t=document){return[...t.querySelectorAll(e)]}function De(e,t){let a;return(...s)=>{clearTimeout(a),a=setTimeout(()=>e(...s),t)}}function He(e){let t=C(".reveal",e);if(!("IntersectionObserver"in window)){t.forEach(s=>s.classList.add("is-visible"));return}let a=new IntersectionObserver(s=>{s.forEach(i=>{i.isIntersecting&&(i.target.classList.add("is-visible"),a.unobserve(i.target))})},{rootMargin:"0px 0px -8% 0px"});t.forEach(s=>a.observe(s))}function O(e){let t=e.dataset.view;return()=>e.dataset.view===t}function F(e){let t=e instanceof Error&&"status"in e&&e.status===503;return`<div class="container"><div class="notice">
    <h2 class="h3">${t?"The data has not been built yet":"Something went wrong"}</h2>
    <p class="caption">${l(e instanceof Error&&e.message||"The request failed.")}</p>
    ${t?'<p class="caption">Run <code>python -m etl.run_pipeline</code> and reload this page.</p>':""}
  </div></div>`}var ge=new Map;function Et(e){return ge.has(e)||ge.set(e,new Intl.NumberFormat("en-GB",{minimumFractionDigits:e,maximumFractionDigits:e})),ge.get(e)}function o(e,t=0){return e==null||Number.isNaN(e)?"\u2013":Et(t).format(e)}function A(e,t,a){let s=o(e,t);return s==="\u2013"||!a?s:`${s} ${a}`}function I(e){if(e==null||Number.isNaN(e))return"\u2013";let t=Math.abs(e);return t>=1e9?`${o(e/1e9,2)} bn EUR`:t>=1e8?`${o(e/1e6,0)} M EUR`:t>=1e6?`${o(e/1e6,1)} M EUR`:`${o(e/1e3,0)} k EUR`}function te(e){return e==null?"\u2013":Math.abs(e)>=1e6?`${o(e/1e6,2)} TWh`:Math.abs(e)>=1e3?`${o(e/1e3,1)} GWh`:`${o(e,0)} MWh`}function Ue(e,t,a=1){if(!e||t===null||t===void 0)return"\u2013";let s=100*(t-e)/e;return`${s>0?"+":s<0?"\u2212":"\xB1"}${o(Math.abs(s),a)} %`}function be(e){let t=e%100;if(t>=11&&t<=13)return`${o(e)}th`;let a={1:"st",2:"nd",3:"rd"};return`${o(e)}${a[e%10]||"th"}`}function Be(e){return e&&e.charAt(0).toUpperCase()+e.slice(1)}var Ve="rackcast-theme",$e=new Set;function q(){return document.documentElement.dataset.theme==="light"?"light":"dark"}function Ye(e){document.querySelectorAll("[data-theme-invert]").forEach(t=>{t.dataset.theme=e==="light"?"dark":"light"})}function ye(e){document.documentElement.dataset.theme=e;try{localStorage.setItem(Ve,e)}catch{}let t=document.querySelector('meta[name="theme-color"]');t&&(t.content=e==="light"?"#C8F135":"#0B3C49");let a=document.getElementById("theme-toggle");a&&a.setAttribute("aria-label",e==="light"?"Switch to dark theme":"Switch to light theme"),Ye(e),$e.forEach(s=>s(e))}function Ge(e){return $e.add(e),()=>$e.delete(e)}function Ze(){ye(q()),document.getElementById("theme-toggle")?.addEventListener("click",()=>{ye(q()==="light"?"dark":"light")}),window.matchMedia?.("(prefers-color-scheme: light)")?.addEventListener?.("change",t=>{let a=null;try{a=localStorage.getItem(Ve)}catch{}a||ye(t.matches?"light":"dark")})}function Ke(){Ye(q())}function we(e=document.documentElement){let t=getComputedStyle(e),a=s=>t.getPropertyValue(s).trim();return{scale:parseFloat(getComputedStyle(document.documentElement).fontSize)/16||1,font:a("--font"),bg:a("--bg"),surface:a("--surface"),ink:a("--ink"),ink2:a("--ink-2"),ink3:a("--ink-3"),line:a("--line"),lineStrong:a("--line-strong"),accentInk:a("--accent-ink"),primary:a("--chart-primary"),series1:a("--chart-series-1"),series2:a("--chart-series-2"),grid:a("--chart-grid"),axis:a("--chart-axis"),muted:a("--chart-muted"),mapLow:a("--map-low"),mapMid:a("--map-mid"),mapHigh:a("--map-high"),mapOff:a("--map-off"),mapLine:a("--map-line")}}var W=new Map,ke=new WeakMap;function St(e){let t=ke.get(e),a=()=>{J&&J.purge(e)};t?t.then(a,a):a()}var Ct=document.fonts?document.fonts.ready:Promise.resolve();Ge(()=>{for(let[e,t]of W)e.isConnected?t():W.delete(e)});function U(){for(let e of W.keys())St(e);W.clear()}var Lt={displayModeBar:!1,responsive:!0,scrollZoom:!1},Tt={charts:"/static/vendor/plotly/charts.js",maps:"/static/vendor/plotly/maps.js"},K={},J=null;function At({maps:e=!1}={}){let t=e?"maps":"charts";return K[t]??(K[t]=import(Tt[t]).then(a=>J=a.default,()=>{throw delete K[t],new Error("The charting library could not be loaded.")})),K[t]}var Nt=new Set(["size","height","ticklen","standoff","xshift","yshift","cornerradius"]),It=new Set(["geojson","x","y","z","lon","lat","locations","customdata","text","style"]);function se(e,t,a=""){if(t===1||e===null||typeof e!="object")return e;if(Array.isArray(e))return e.map(i=>se(i,t,a));let s={};for(let[i,n]of Object.entries(e)){if(It.has(i)){s[i]=n;continue}let c=Nt.has(i)||a==="margin"&&"lrtb".includes(i)&&i.length===1||i==="width"&&a==="line";c&&typeof n=="number"?s[i]=n*t:c&&Array.isArray(n)&&n.every(r=>typeof r=="number")?s[i]=n.map(r=>r*t):s[i]=typeof n=="object"?se(n,t,i):n}return s}var ae=null;window.addEventListener("resize",()=>{let e=we().scale;if(ae!==null&&e!==ae)for(let[t,a]of W)t.isConnected&&a();ae=e});function ie(e,t){if(console.error(t),!e.isConnected)return;e.classList.remove("skeleton");let a=t instanceof Error&&t.message||"This chart could not be drawn.";f(e,`<p class="chart-failed" role="status">${l(a)} Reload the page to try again.</p>`)}async function j(e,t,a={},{redrawOnTheme:s=!1,afterRender:i,maps:n=!1}={}){try{await Promise.all([Ct,At({maps:n})])}catch(r){return ie(e,r),null}let c=async()=>{if(await(ke.get(e)||Promise.resolve()).catch(()=>{}),!e.isConnected)return;let r=we();ae=r.scale;let d=t(r),u={data:se(d.data,r.scale),layout:se(d.layout,r.scale)},g=q();s&&e.dataset.theme&&e.dataset.theme!==g&&(J.purge(e),delete e.dataset.bound),e.dataset.theme=g;let k=J.react(e,u.data,u.layout,{...Lt,...a});ke.set(e,k),await k,i&&i(e)};W.set(e,c);try{await c()}catch(r){return W.delete(e),ie(e,r),null}return e}function ne(e,t){let a=e.trim();if(a.startsWith("rgba")||a.startsWith("rgb")){let d=a.replace(/rgba?\(|\)/g,"").split(",").map(u=>u.trim());return`rgba(${d[0]}, ${d[1]}, ${d[2]}, ${t})`}let s=a.replace("#",""),i=s.length===3?s.split("").map(d=>d+d).join(""):s,[n,c,r]=[0,2,4].map(d=>parseInt(i.slice(d,d+2),16));return`rgba(${n}, ${c}, ${r}, ${t})`}function D(e,t={}){let a={paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",font:{family:e.font,size:13,color:e.ink2},margin:{l:8,r:12,t:12,b:8},showlegend:!1,hoverlabel:{bgcolor:e.surface,bordercolor:e.lineStrong,font:{family:e.font,color:e.ink,size:13},align:"left"},xaxis:{showgrid:!1,zeroline:!1,showline:!0,linecolor:e.axis,ticks:"outside",tickcolor:e.axis,ticklen:4,tickfont:{color:e.ink3,size:12},automargin:!0,fixedrange:!0},yaxis:{gridcolor:e.grid,zeroline:!1,showline:!1,tickfont:{color:e.ink3,size:12},automargin:!0,fixedrange:!0}};for(let[s,i]of Object.entries(t))a[s]=typeof i=="object"&&!Array.isArray(i)&&a[s]?{...a[s],...i}:i;return a}function re(e,{history:t,forecast:a,unit:s,digits:i=1,height:n=380,tickformat:c}){return j(e,r=>{let d=r.primary,u=t.x[t.x.length-1],g=t.y[t.y.length-1],k=[u,...a.x],m=(T,h,$,x)=>({x:[...k,...[...k].reverse()],y:[g,...a[h],...[...a[T]].reverse(),g],type:"scatter",mode:"lines",fill:"toself",fillcolor:ne(d,$),line:{width:0},hoverinfo:"skip",name:x}),y=`,.${i}f`;return{data:[m("lower_95","upper_95",.12,"95 % interval"),m("lower_80","upper_80",.22,"80 % interval"),{x:t.x,y:t.y,type:"scatter",mode:"lines",name:"Observed",line:{color:r.ink,width:2},hovertemplate:`<b>%{y:${y}} ${s}</b><br>%{x|%Y}<br>Observed<extra></extra>`},{x:k,y:[g,...a.value],type:"scatter",mode:"lines",name:"Forecast",line:{color:d,width:2.5,dash:"dash"},customdata:[[g,g],...a.value.map((T,h)=>[a.lower_95[h],a.upper_95[h]])],hovertemplate:`<b>%{y:${y}} ${s}</b><br>%{x|%Y}<br>95 %: %{customdata[0]:${y}}\u2013%{customdata[1]:${y}}<extra>Forecast</extra>`}],layout:D(r,{height:n,hovermode:"closest",xaxis:{type:"date",tickformat:c||"%Y"},yaxis:{title:{text:s,font:{size:12,color:r.ink3},standoff:8},tickformat:","},shapes:[{type:"line",xref:"x",yref:"paper",x0:u,x1:u,y0:0,y1:1,line:{color:r.lineStrong,width:1,dash:"dot"}}],annotations:[{x:u,y:1,xref:"x",yref:"paper",text:"FORECAST",showarrow:!1,xanchor:"left",xshift:8,yanchor:"top",font:{size:11,color:r.ink3,family:r.font}}]})}})}function jt(e,t){if(e.length<=t)return e;let a=[""];for(let s of e.split(" ")){let i=a[a.length-1];i&&i.length+s.length+1>t?a.push(s):a[a.length-1]=i?`${i} ${s}`:s}return a.join("<br>")}function Je(e){let t=e.clientWidth||600;return t<420?16:t<640?24:60}function Xe(e,{labels:t,values:a,max:s=100,suffix:i="",height:n}){return j(e,c=>({data:[{type:"bar",orientation:"h",x:a,y:t,marker:{color:c.primary,cornerradius:4},text:a.map(r=>o(r,0)+i),textposition:"outside",cliponaxis:!1,textfont:{color:c.ink,size:13,family:c.font},hovertemplate:`<b>%{x:.1f}${i}</b><br>%{y}<extra></extra>`}],layout:D(c,{height:n||64+t.length*38,bargap:.42,margin:{l:8,r:36,t:4,b:8},xaxis:{range:[0,s*1.04],showline:!1,ticks:"",showgrid:!0,gridcolor:c.grid,tickfont:{color:c.ink3,size:11}},yaxis:{autorange:"reversed",showgrid:!1,ticks:"outside",ticklen:10,tickcolor:"rgba(0,0,0,0)",tickfont:{color:c.ink2,size:13}}})}))}function Qe(e,t){let a=[...t].reverse();return j(e,s=>({data:[{type:"bar",orientation:"h",x:a.map(i=>i.shap),y:a.map(i=>jt(i.label,Je(e))),marker:{color:a.map(i=>i.shap>=0?s.series1:s.series2),cornerradius:4},customdata:a.map(i=>[i.value,i.label]),hovertemplate:"<b>%{x:+.3f}</b> log-odds<br>%{customdata[1]}<br>Value: %{customdata[0]:,.2f}<extra></extra>"}],layout:D(s,{height:64+a.length*(Je(e)<30?52:40),bargap:.42,margin:{l:8,r:16,t:4,b:8},xaxis:{zeroline:!0,zerolinecolor:s.axis,zerolinewidth:1,showline:!1,ticks:"",showgrid:!0,gridcolor:s.grid,title:{text:"Effect on the market-fit log-odds",font:{size:12,color:s.ink3}}},yaxis:{showgrid:!1,ticks:"outside",ticklen:10,tickcolor:"rgba(0,0,0,0)",tickfont:{color:s.ink2,size:13}}})}))}function et(e,t,a){let s=t.filter((i,n)=>a[n]);return s.length?{shapes:[{type:"rect",xref:"x",yref:"paper",x0:s[0]-.5,x1:s[s.length-1]+.5,y0:0,y1:1,fillcolor:e.muted,opacity:.45,line:{width:0},layer:"below"}],annotations:[{x:s[0]-.5,y:1,xref:"x",yref:"paper",xanchor:"left",yanchor:"top",xshift:8,showarrow:!1,text:"BEYOND THE FORECAST",font:{size:10.5,color:e.ink3,family:e.font}}]}:{shapes:[],annotations:[]}}function tt(e,t){return j(e,a=>{let s=t.year,i=d=>t.staff_cost_eur[d]+t.other_cost_eur[d]+t.network_cost_eur[d],n=s.map((d,u)=>(t.electricity_cost_low_eur[u]+i(u))/1e6),c=s.map((d,u)=>(t.electricity_cost_high_eur[u]+i(u))/1e6),r=et(a,s,t.extrapolated);return{data:[{x:[...s,...[...s].reverse()],y:[...c,...[...n].reverse()],type:"scatter",mode:"lines",fill:"toself",fillcolor:ne(a.series2,.18),line:{width:0},hoverinfo:"skip",name:"80 % price range"},{x:s,y:t.operating_cost_eur.map(d=>d/1e6),type:"scatter",mode:"lines+markers",name:"Operating cost",line:{color:a.series2,width:2.5},marker:{size:7,color:a.series2},customdata:s.map((d,u)=>[n[u],c[u]]),hovertemplate:"<b>%{y:,.1f} M EUR</b> operating cost<br>80 %: %{customdata[0]:,.1f}\u2013%{customdata[1]:,.1f}<extra>%{x}</extra>"},{x:s,y:t.revenue_eur.map(d=>d/1e6),type:"scatter",mode:"lines+markers",name:"Revenue",line:{color:a.series1,width:2.5},marker:{size:7,color:a.series1,symbol:"diamond"},hovertemplate:"<b>%{y:,.1f} M EUR</b> revenue<extra>%{x}</extra>"}],layout:D(a,{height:340,hovermode:"x unified",xaxis:{dtick:s.length>12?4:2,tickformat:"d",tickangle:0},yaxis:{rangemode:"tozero",title:{text:"Million EUR per year",font:{size:12,color:a.ink3},standoff:8}},...r})}})}function at(e,t){return j(e,a=>{let s=t.year,i=et(a,s,t.extrapolated);return{data:[{x:[...s,...[...s].reverse()],y:[...t.carbon_footprint_high_t,...[...t.carbon_footprint_low_t].reverse()],type:"scatter",mode:"lines",fill:"toself",fillcolor:ne(a.series2,.18),line:{width:0},hoverinfo:"skip",name:"80 % range"},{x:s,y:t.carbon_footprint_t,type:"scatter",mode:"lines+markers",name:"Carbon footprint",line:{color:a.series2,width:2.5},marker:{size:7,color:a.series2},hovertemplate:"<b>%{y:,.0f} t CO2-eq</b> carbon footprint<extra>%{x}</extra>"},{x:s,y:t.indirect_emissions_t,type:"scatter",mode:"lines+markers",name:"Indirect emissions",line:{color:a.series1,width:2.5},marker:{size:7,color:a.series1,symbol:"diamond"},hovertemplate:"<b>%{y:,.0f} t CO2-eq</b> indirect emissions<extra>%{x}</extra>"}],layout:D(a,{height:340,hovermode:"x unified",xaxis:{dtick:s.length>12?4:2,tickformat:"d",tickangle:0},yaxis:{rangemode:"tozero",tickformat:",",title:{text:"t CO2-eq per year",font:{size:12,color:a.ink3},standoff:8}},...i})}})}function st(e,t){let a=[...t].sort((s,i)=>i.mape_pct-s.mape_pct);return j(e,s=>({data:[{type:"bar",orientation:"h",x:a.map(i=>i.mape_pct),y:a.map(i=>i.method.replace("_"," ")),marker:{color:a.map(i=>i.selected?s.primary:s.muted),cornerradius:4},text:a.map(i=>`${o(i.mape_pct,2)} %${i.selected?"  SELECTED":""}`),textposition:"outside",cliponaxis:!1,textfont:{color:s.ink,size:12.5,family:s.font},hovertemplate:"<b>%{x:.2f} %</b> MAPE<br>%{y}<extra></extra>"}],layout:D(s,{height:60+a.length*44,bargap:.4,margin:{l:8,r:16,t:4,b:8},xaxis:{range:[0,Math.max(...a.map(i=>i.mape_pct))*1.65],showline:!1,ticks:"",showgrid:!0,gridcolor:s.grid,title:{text:"Backtest MAPE (%)",font:{size:12,color:s.ink3}}},yaxis:{showgrid:!1,tickfont:{color:s.ink2,size:13}}})}))}function it(e,{history:t,forecast:a}){return j(e,s=>{let i=t.x[t.x.length-1],n=t.y[t.y.length-1],c=[i,...a.x];return{data:[{x:[...c,...[...c].reverse()],y:[n,...a.upper_80,...[...a.lower_80].reverse(),n],type:"scatter",mode:"lines",fill:"toself",fillcolor:ne(s.primary,.16),line:{width:0},hoverinfo:"skip"},{x:t.x,y:t.y,type:"scatter",mode:"lines",line:{color:s.ink,width:1.8},hoverinfo:"skip"},{x:c,y:[n,...a.value],type:"scatter",mode:"lines",line:{color:s.primary,width:2.2,dash:"dash"},hoverinfo:"skip"}],layout:{...D(s),height:96,margin:{l:0,r:0,t:6,b:6},xaxis:{visible:!1,fixedrange:!0},yaxis:{visible:!1,fixedrange:!0}}}},{staticPlot:!0})}var Te={};ee(Te,{attachSearch:()=>ot,render:()=>Bt,update:()=>Vt});var xe=new Map,B=class extends Error{constructor(t,a){super(t),this.status=a}};function zt(e){return Array.isArray(e)?e.map(t=>{let a=Array.isArray(t?.loc)?t.loc.filter(i=>i!=="body").join(" "):"",s=typeof t?.msg=="string"?t.msg:"invalid value";return a?`${a}: ${s}`:s}).join("; "):JSON.stringify(e)}async function nt(e){if(e.ok)return e.json();let t=e.statusText;try{let a=await e.json();t=typeof a.detail=="string"?a.detail:zt(a.detail)}catch{}throw new B(t,e.status)}function M(e,{fresh:t=!1}={}){let a=xe.get(e);if(!t&&a)return a;let s=fetch(e,{headers:{Accept:"application/json"}}).then(nt);return xe.set(e,s),s.catch(()=>xe.delete(e)),s}function _e(e,t,a){return fetch(e,{method:"POST",headers:{"Content-Type":"application/json",Accept:"application/json"},body:JSON.stringify(t),signal:a}).then(nt)}var Ot={energy:'<path d="M13 2.5 5.5 13.5h6l-1 8 8-11.5h-6l.5-7.5Z"/>',connectivity:'<path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M8 15.5a5.6 5.6 0 0 1 8 0"/><path d="M2 9.3a14.2 14.2 0 0 1 20 0"/><circle cx="12" cy="19" r="1.4"/>',water:'<path d="M12 3c3.6 4.4 6 7.8 6 10.8a6 6 0 0 1-12 0C6 10.8 8.4 7.4 12 3Z"/><path d="M9.5 14.5a2.6 2.6 0 0 0 2.6 2.6"/>',climate:'<path d="M10 4.5a2.5 2.5 0 0 1 5 0v9.3a4.5 4.5 0 1 1-5 0Z"/><path d="M12.5 10v6"/><path d="M18.5 6h2.5M18.5 9.5h2"/>',land:'<path d="m3 7 6-2.5 6 2.5 6-2.5v12.5L15 19.5 9 17l-6 2.5Z"/><path d="M9 4.5V17M15 7v12.5"/>',risk:'<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.2 7.5 9.5 4.4-1.3 7.5-4.9 7.5-9.5V6Z"/><path d="M12 8.5v4.5"/><circle cx="12" cy="16" r=".6"/>',socioeconomic:'<circle cx="9" cy="8" r="3.2"/><path d="M3 19.5c.6-3.4 3-5.5 6-5.5s5.4 2.1 6 5.5"/><path d="M16 5.3a3.2 3.2 0 0 1 0 5.4M17.6 14.4c1.8.7 3 2.5 3.4 5.1"/>',environmental:'<path d="M5 19c0-8 5-13.5 15-14-.4 9.5-6 14.5-13 14"/><path d="M5 19c3-4.5 6-7 9.5-8.5"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',arrow:'<path d="M4.5 12h14.5"/><path d="m13.5 6.5 5.5 5.5-5.5 5.5"/>',chevron:'<path d="m6 9 6 6 6-6"/>',reset:'<path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4.5v4h4"/>',pin:'<path d="M12 21s-6.5-6.2-6.5-11.2a6.5 6.5 0 0 1 13 0C18.5 14.8 12 21 12 21Z"/><circle cx="12" cy="9.8" r="2.3"/>',server:'<rect x="4" y="3.5" width="16" height="7" rx="1.6"/><rect x="4" y="13.5" width="16" height="7" rx="1.6"/><path d="M8 7h.01M8 17h.01M12 7h5M12 17h5"/>'};function w(e,t=""){return`<svg class="${t}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${Ot[e]||""}</svg>`}var Me=null;function qt(){return Me??(Me=fetch("/api/geo/municipalities").then(e=>{if(!e.ok)throw new Error("The municipal boundaries could not be loaded.");return e.json()})),Me}var Ee=null;async function Ce(){if(!Ee){let e=await M("/api/municipalities");Ee=new Map(e.map(t=>[t.code,t]))}return Ee}var P={west:-13.3,east:4.6,south:34,north:44};function oe(e){let t=e*Math.PI/180;return Math.log(Math.tan(Math.PI/4+t/2))}function Pt(e,t){let a=Math.log2(e*360/(512*(P.east-P.west))),s=Math.log2(t*2*Math.PI/(512*(oe(P.north)-oe(P.south)))),i=(oe(P.north)+oe(P.south))/2,n=(2*Math.atan(Math.exp(i))-Math.PI/2)*(180/Math.PI);return{center:{lon:(P.west+P.east)/2,lat:n},zoom:Math.min(a,s)-.08}}function Rt(e,t){let a=e.features.find(r=>r.id===t);if(!a)return null;let s=1/0,i=-1/0,n=1/0,c=-1/0;for(let r of a.geometry.coordinates)for(let[d,u]of r[0])s=Math.min(s,d),i=Math.max(i,d),n=Math.min(n,u),c=Math.max(c,u);return{lon:(s+i)/2,lat:(n+c)/2}}var Se=new Map;function Ft(e){let t=`${q()}:${e}`;return Se.has(t)||Se.set(t,{id:`rackcast-${q()}`,version:8,sources:{},layers:[{id:"background",type:"background",paint:{"background-color":e}}]}),Se.get(t)}function Wt(e){return[[0,e.mapLow],[.5,e.mapMid],[1,e.mapHigh]]}function rt(e,t){let a=e.filter(s=>s!=null).sort((s,i)=>s-i);return a.length?a[Math.min(a.length-1,Math.max(0,Math.round(t*(a.length-1))))]:0}function Dt(e){return e.dataset.seen||!("IntersectionObserver"in window)?Promise.resolve():new Promise(t=>{let a=new IntersectionObserver(s=>{s.some(i=>i.isIntersecting)&&(a.disconnect(),e.dataset.seen="true",t())},{rootMargin:"300px 0px"});a.observe(e)})}async function V(e,{codes:t,values:a,muted:s=[],highlight:i,label:n="Viability",onSelect:c}){if(e.querySelector(".main-svg")||e.classList.add("skeleton"),await Dt(e),!e.isConnected)return null;let r,d;try{[r,d]=await Promise.all([qt(),Ce()])}catch(h){return ie(e,h),null}e.classList.remove("skeleton");let u=r.rackcast?.canary_frame||[],g=rt(a,.02),k=rt(a,.98),m=i?Rt(r,i):null,y=h=>{let $=d.get(h);return $?[$.name,$.province]:[h,""]};return await j(e,h=>{let $=Pt(e.clientWidth||800,e.clientHeight||560),x=[];if(s.length&&x.push({type:"choroplethmap",geojson:r,featureidkey:"properties.municipality_code",locations:s,z:s.map(()=>0),colorscale:[[0,h.mapOff],[1,h.mapOff]],showscale:!1,marker:{line:{color:h.mapLine,width:.25}},customdata:s.map(y),hovertemplate:"<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Does not pass the checks<extra></extra>"}),x.push({type:"choroplethmap",geojson:r,featureidkey:"properties.municipality_code",locations:t,z:a,zmin:g,zmax:k,colorscale:Wt(h),showscale:!1,marker:{line:{color:h.mapLine,width:.25}},customdata:t.map(y),hovertemplate:`<b>%{customdata[0]}</b><br>%{customdata[1]}<br>${n} %{z:.1f}<extra></extra>`}),i&&x.push({type:"choroplethmap",geojson:r,featureidkey:"properties.municipality_code",locations:[i],z:[1],colorscale:[[0,"rgba(0,0,0,0)"],[1,"rgba(0,0,0,0)"]],showscale:!1,marker:{line:{color:h.ink,width:2.5}},hoverinfo:"skip"}),m){let[z,xt]=y(i);x.push({type:"scattermap",mode:"markers",lon:[m.lon],lat:[m.lat],marker:{size:22,color:h.ink,opacity:.25},hoverinfo:"skip"}),x.push({type:"scattermap",mode:"markers",lon:[m.lon],lat:[m.lat],marker:{size:11,color:h.accentInk},customdata:[[z,xt]],hovertemplate:"<b>%{customdata[0]}</b><br>%{customdata[1]}<extra></extra>"})}return u.length&&x.push({type:"scattermap",mode:"lines",lon:u.map(z=>z[0]),lat:u.map(z=>z[1]),line:{color:h.axis,width:1},hoverinfo:"skip"}),{data:x,layout:{paper_bgcolor:"rgba(0,0,0,0)",margin:{l:0,r:0,t:0,b:0},showlegend:!1,dragmode:"pan",hoverlabel:{bgcolor:h.surface,bordercolor:h.lineStrong,font:{family:h.font,color:h.ink,size:13}},map:{style:Ft(h.surface),center:$.center,zoom:$.zoom}}}},{},{redrawOnTheme:!0,afterRender:T,maps:!0}),{zmin:g,zmax:k};function T(h){!c||h.dataset.bound||(h.dataset.bound="true",h.on("plotly_click",$=>{let x=$.points&&$.points[0],z=x&&(x.location||(x.lon!==void 0?i:void 0));z&&c(z)}))}}var E,Y=[];function Le(e){return e.normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase()}function ot(e,t,a,s="Search 8,132 municipalities"){f(e,`<div class="search">
    ${w("search")}
    <input class="input" type="search" role="combobox" aria-expanded="false" aria-controls="suggestions" aria-autocomplete="list" aria-label="Search a municipality" placeholder="${l(s)}" autocomplete="off">
    <ul class="suggestions" id="suggestions" role="listbox" aria-label="Municipalities" hidden></ul>
    <span class="visually-hidden search-status" role="status" aria-live="polite"></span>
  </div>`);let i=p("input",e),n=p("ul",e),c=t.map(m=>({...m,key:Le(`${m.name} ${m.province}`)})),r=[],d=-1,u=()=>{n.hidden=!0,i.setAttribute("aria-expanded","false"),d=-1},g=()=>{f(n,r.map((m,y)=>`<li role="option" id="option-${m.code}" data-code="${m.code}" aria-selected="${y===d}">
        <strong>${l(m.name)}</strong><span>${l(m.province)} &middot; #${m.rank}</span></li>`).join("")),r.length||f(n,'<li class="suggestions-empty" role="option" aria-disabled="true">No municipality matches this search</li>'),n.hidden=!1,i.setAttribute("aria-expanded","true"),i.setAttribute("aria-activedescendant",d>=0?`option-${r[d].code}`:"")},k=m=>{i.value="",u(),a(m)};i.addEventListener("input",()=>{let m=Le(i.value.trim());if(!m){r=[],u();return}let y=h=>{let $=Le(h.name);return $===m?0:$.startsWith(m)?1:$.split(/[\s/-]+/).some(x=>x.startsWith(m))?2:h.key.includes(m)?3:9};r=c.map(h=>({item:h,rank:y(h)})).filter(h=>h.rank<9).sort((h,$)=>h.rank-$.rank||(h.rank===1?h.item.name.length-$.item.name.length:0)||h.item.rank-$.item.rank).slice(0,8).map(h=>h.item),d=r.length?0:-1,g();let T=p(".search-status",e);T&&(T.textContent=r.length?`${r.length} suggestions`:"No municipality matches this search")}),i.addEventListener("keydown",m=>{m.key==="ArrowDown"&&r.length?(d=(d+1)%r.length,g(),m.preventDefault()):m.key==="ArrowUp"&&r.length?(d=(d-1+r.length)%r.length,g(),m.preventDefault()):m.key==="Enter"&&d>=0&&r.length?(k(r[d].code),m.preventDefault()):m.key==="Escape"&&u()}),n.addEventListener("mousedown",m=>{let y=m.target instanceof Element?m.target.closest("li[data-code]"):null;y instanceof HTMLElement&&y.dataset.code&&k(y.dataset.code)}),i.addEventListener("blur",()=>setTimeout(u,120))}function Ht(e){return e==null?"\u2013":typeof e=="boolean"?e?"Yes":"No":Number.isInteger(e)?o(e):o(e,Math.abs(e)>=100?0:Math.abs(e)>=10?1:2)}function Ut(e){return`<article class="card reveal">
    <div class="card-head card-head--center"><div class="row"><span class="domain-icon">${w(e.key)}</span><h3 class="card-title">${l(e.label)}</h3></div></div>
    <dl class="definition-list">${e.items.map(t=>`<div><dt>${l(t.label)}</dt><dd>${Ht(t.value)}</dd></div>`).join("")}</dl>
  </article>`}function ce(e,t,a=""){return`<div class="card stat kpi"><span class="stat-label">${e}</span><span class="stat-value">${t}</span>${a?`<span class="stat-note">${a}</span>`:""}</div>`}async function ct(e){let t=await M(`/api/municipalities/${encodeURIComponent(e)}`);U(),document.title="RackCast",f(p("#muni-head",E),`
    <p class="eyebrow">Municipality profile</p>
    <div class="page-head-row">
      <div class="stack stack--sm">
        <h1 class="h1">${l(t.name)}</h1>
        <div class="row"><span class="pill">${be(t.rank)} of ${o(t.total)}</span>
          <span class="muted">${l(t.province)} &middot; ${l(t.region)} &middot; INE ${l(t.code)}</span></div>
      </div>
      <div class="row">
        <a class="btn btn-primary" href="#/simulator?municipality=${t.code}">Simulate here ${w("arrow")}</a>
      </div>
    </div>`);let a=t.demand,s={x:a.history.x.map(n=>`${n}-01-01`),y:a.history.y.map(n=>n/1e3)},i=a.forecast.year?{x:a.forecast.year.map(n=>`${n}-01-01`),...Object.fromEntries(["value","lower_80","upper_80","lower_95","upper_95"].map(n=>[n,a.forecast[n].map(c=>c/1e3)]))}:null;f(p("#muni-body",E),`
    <div class="grid grid-4">
      ${ce("Viability score",`${o(t.viability,1)}<small>/100</small>`,`${be(t.rank)} most viable in Spain`)}
      ${ce("Suitability",`${o(t.suitability,1)}<small>/100</small>`,"Eight weighted domains")}
      ${ce("Market fit",`${o(t.market_fit,1)}<small>/100</small>`,"Similarity to today's data center sites")}
      ${ce("Population",o(t.population),t.data_centers?`${t.data_centers} data center${t.data_centers>1?"s":""} today`:"No data center today")}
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
        <div class="map map--short" id="locator-map" role="img" aria-label="Location of ${l(t.name)}"></div>
      </div>
    </div>
    <div class="section-head section-head--flush">
      <p class="eyebrow">Indicators</p>
      <h2 class="h2">The territory, <em>domain by domain</em></h2>
    </div>
    <div class="grid grid-4">${t.profile.map(Ut).join("")}</div>`),Xe(p("#domain-chart",E),{labels:t.domains.map(n=>n.label),values:t.domains.map(n=>n.score)}),Qe(p("#shap-chart",E),t.drivers.slice(0,8)),i&&re(p("#demand-chart",E),{history:s,forecast:i,unit:"GWh",digits:1,height:340}),V(p("#locator-map",E),{codes:Y.map(n=>n.code),values:Y.map(n=>n.score),highlight:t.code,onSelect:n=>{location.hash=`#/explore/${n}`}}),E.querySelectorAll(".reveal").forEach(n=>n.classList.add("is-visible"))}async function Bt(e,t){let a=O(e),s=await M("/api/municipalities");if(await Ce(),await M(`/api/municipalities/${encodeURIComponent(t[0]||s[0].code)}`).catch(()=>{}),!!a()){E=e,Y=s,f(E,`
    <section class="page-head">
      <div class="container">
        <div id="muni-head"></div>
        <div id="muni-search"></div>
      </div>
    </section>
    <section class="page-body">
      <div class="container stack stack--lg" id="muni-body"></div>
    </section>`),ot(p("#muni-search",E),Y,i=>{location.hash=`#/explore/${i}`});try{await ct(t[0]||Y[0].code)}catch(i){f(p("#muni-head",E),'<p class="eyebrow">Municipality profile</p><h1 class="h1">Municipality not found</h1>'),f(p("#muni-body",E),F(i))}}}async function Vt(e){let t=p("#muni-body",E);t.classList.add("is-updating"),t.setAttribute("aria-busy","true");try{await ct(e[0]||Y[0].code)}catch(a){f(t,F(a))}finally{t.classList.remove("is-updating"),t.removeAttribute("aria-busy")}window.scrollTo({top:0,behavior:"smooth"})}var je={};ee(je,{render:()=>Gt,update:()=>Zt});var N,le,_,Yt={sarima:"Seasonal ARIMA",arima:"ARIMA",ets:"Exponential smoothing (ETS)",naive:"Naive (last value)",seasonal_naive:"Seasonal naive",drift:"Drift (average change)",mean:"Historical mean"};function de(e){return le.variables.find(t=>t.variable===e)||le.variables[0]}function lt(e){let t=de(e.get("variable"));return pt({variable:t.variable,scope:e.get("scope")||"",frequency:e.get("frequency")||""})}function dt(e,t){return e.scopes.find(a=>a.code===t)||e.scopes[0]}function pt(e){let t=de(e.variable),a=dt(t,e.scope),s=a.frequencies.includes(e.frequency)?e.frequency:a.frequencies[0];return{variable:t.variable,scope:a.code,frequency:s}}function Ae(e){_=pt(e);let t=new URLSearchParams(_).toString();history.replaceState(null,"",`#/forecasts?${t}`),Ne(),Ie()}function Ne(){let e=de(_.variable),t=dt(e,_.scope);f(p("#fc-controls",N),`
    <div class="tabs" role="tablist" aria-label="Variable">
      ${le.variables.map(s=>`<button type="button" role="tab" data-variable="${s.variable}" aria-selected="${s.variable===_.variable}">${l(s.label)}</button>`).join("")}
    </div>
    <div class="toolbar">
      <label class="field field--scope"><span class="field-label">Scope</span>
        <select class="select" id="fc-scope">${e.scopes.map(s=>`<option value="${s.code}" ${s.code===_.scope?"selected":""}>${l(s.name)}</option>`).join("")}</select></label>
      <div class="field"><span class="field-label" id="fc-frequency-label">Frequency</span>
        <div class="segmented segmented--frequency" role="group" aria-labelledby="fc-frequency-label">
          ${["year","month"].map(s=>`<button type="button" data-frequency="${s}" aria-pressed="${s===_.frequency}" ${t.frequencies.includes(s)?"":"disabled"}>${s==="year"?"Yearly":"Monthly"}</button>`).join("")}
        </div></div>
    </div>`),C("[data-variable]",N).forEach(s=>s.addEventListener("click",()=>{let i=de(s.dataset.variable);Ae({variable:i.variable,scope:i.scopes[0].code,frequency:i.scopes[0].frequencies[0]})}));let a=p("#fc-scope",N);a.addEventListener("change",()=>Ae({..._,scope:a.value})),C("[data-frequency]",N).forEach(s=>{let i=s;i.addEventListener("click",()=>{!i.disabled&&i.dataset.frequency&&Ae({..._,frequency:i.dataset.frequency})})})}async function Ie(){let e={..._},t=p("#fc-body",N);t.classList.add("is-updating"),t.setAttribute("aria-busy","true");let a;try{a=await M(`/api/forecasts/series?variable=${e.variable}&scope=${e.scope}&frequency=${e.frequency}`)}catch(u){f(t,F(u));return}finally{t.classList.remove("is-updating"),t.removeAttribute("aria-busy")}if(_.variable!==e.variable||_.scope!==e.scope||_.frequency!==e.frequency)return;U();let s=a.accuracy.find(u=>u.selected)||a.accuracy[0],i=a.forecast,n=i.value.length-1,c=a.history.y[a.history.y.length-1],r=a.frequency==="month",d=i.x.map((u,g)=>`<tr><td>${r?u.slice(0,7):u.slice(0,4)}</td><td class="right"><strong>${o(i.value[g],a.digits)}</strong></td>
      <td class="right">${o(i.lower_80[g],a.digits)}\u2013<wbr>${o(i.upper_80[g],a.digits)}</td>
      <td class="right">${o(i.lower_95[g],a.digits)}\u2013<wbr>${o(i.upper_95[g],a.digits)}</td></tr>`).join("");f(p("#fc-body",N),`
    <div class="card">
      <div class="card-head">
        <div><h2 class="card-title">${l(a.label)} &middot; ${l(a.scope_name)}</h2>
          <p class="caption">${r?"Monthly":"Yearly"} values in ${l(a.unit)}, observed and forecast to ${i.x[n].slice(0,4)}</p></div>
      </div>
      <div class="legend"><span class="legend-swatch legend-swatch--line"><i class="swatch-observed"></i>Observed</span><span class="legend-swatch legend-swatch--line"><i class="swatch-forecast"></i>Forecast (median)</span><span class="legend-swatch"><i class="swatch-band-80"></i>80 % interval</span><span class="legend-swatch"><i class="swatch-band-95"></i>95 % interval</span></div>
      <div class="chart chart--tall" id="fc-chart"></div>
    </div>
    <div class="grid grid-4">
      <div class="card stat kpi"><span class="stat-label">Last observed</span><span class="stat-value">${o(c,a.digits)}<small>${l(a.unit)}</small></span><span class="stat-note">${a.history.x[a.history.x.length-1].slice(0,r?7:4)}</span></div>
      <div class="card stat kpi"><span class="stat-label">Forecast ${i.x[n].slice(0,r?7:4)}</span><span class="stat-value">${o(i.value[n],a.digits)}<small>${l(a.unit)}</small></span><span class="stat-note">95 %: ${o(i.lower_95[n],a.digits)}\u2013${o(i.upper_95[n],a.digits)}</span></div>
      <div class="card stat kpi"><span class="stat-label">Backtest error</span><span class="stat-value">${o(s.mape_pct,2)}<small>% MAPE</small></span><span class="stat-note">${s.forecasts} forecasts checked against reality</span></div>
      <div class="card stat kpi"><span class="stat-label">Interval coverage</span><span class="stat-value">${o(s.coverage_95_pct,0)}<small>%</small></span><span class="stat-note">Actual values inside the 95 % interval</span></div>
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Selected model</h2><p class="caption">Chosen by the lowest backtest error among the candidates of its group</p></div></div>
        <dl class="definition-list">
          <div><dt>Method</dt><dd>${l(Yt[a.method]||a.method)}</dd></div>
          <div><dt>Specification</dt><dd>${l(a.specification)}</dd></div>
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
      <div class="card-head"><div><h2 class="card-title" id="fc-table-title">Forecast values</h2><p class="caption">${l(a.unit)}; medians of 1,000 simulated paths with their intervals</p></div></div>
      <div class="table-wrap${r?' table-wrap--scroll" tabindex="0" role="region" aria-labelledby="fc-table-title':""}"><table class="table table--static">
        <thead><tr><th>${r?"Month":"Year"}</th><th class="right">Forecast</th><th class="right">80 % interval</th><th class="right">95 % interval</th></tr></thead>
        <tbody>${d}</tbody>
      </table></div>
    </div>`),re(p("#fc-chart",N),{history:a.history,forecast:i,unit:a.unit,digits:a.digits,height:440,tickformat:"%Y"}),st(p("#fc-accuracy",N),a.accuracy)}async function Gt(e,t,a){let s=O(e),i=await M("/api/forecasts");s()&&(N=e,le=i,_=lt(a),f(N,`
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
    </section>`),Ne(),await Ie())}async function Zt(e,t){_=lt(t),Ne(),await Ie()}var ze={};ee(ze,{render:()=>ta});var Kt=["air","adiabatic","evaporative","immersion"];function Jt(){let e=[{y:202,width:150,delay:250},{y:262,width:105,delay:350},{y:322,width:75,delay:450}];return`<svg viewBox="0 0 540 470" role="img" aria-label="The RackCast mark: server racks whose bars extend into forecasts">
    <path class="rack-band" d="M300 150 L530 70 L530 250 Z"/>
    <path class="rack-frame" d="M330 60H105a30 30 0 0 0-30 30v300a30 30 0 0 0 30 30h225"/>
    <rect class="rack-bar rack-bar--accent rack-delay-100" x="120" y="135" width="165" height="45" rx="15"/>
    <rect class="rack-bar rack-bar--accent rack-delay-500" x="307" y="135" width="38" height="45" rx="11"/>
    <rect class="rack-bar rack-bar--accent rack-delay-600" x="367" y="135" width="30" height="45" rx="11"/>
    <circle class="rack-dot rack-delay-750" cx="439" cy="157.5" r="26"/>
    ${e.map(t=>`<rect class="rack-bar rack-delay-${t.delay}" x="120" y="${t.y}" width="${t.width}" height="38" rx="11"/>`).join("")}
    ${e.map((t,a)=>`<path class="rack-forecast" d="M${120+t.width+22} ${t.y+19}H${470-a*40}"/>`).join("")}
    <path class="rack-forecast" d="M470 157.5 L530 110"/>
    <path class="rack-forecast" d="M470 157.5 L530 205"/>
  </svg>`}function G(e,t,a=""){return`<div class="card stat stat-card reveal">
    <span class="stat-value">${e}</span>
    <span class="stat-label">${t}</span>
    ${a?`<span class="stat-note">${a}</span>`:""}
  </div>`}function Xt(e,t){let a=o(e.last_forecast.value,e.digits);return`<a class="card forecast-card reveal" href="#/forecasts?variable=${e.variable}${e.variable==="co2_intensity_t_per_mwh"?"&scope=PEN":""}">
    <div class="card-head">
      <div>
        <h3 class="card-title">${l(e.label)}</h3>
        <p class="caption">${l(e.scope_name)} &middot; ${e.last_forecast.year} forecast</p>
      </div>
      ${w("arrow")}
    </div>
    <div class="stat">
      <span class="stat-value">${a}<small>${l(e.unit)}</small></span>
      <span class="delta">${Ue(e.last_observed.value,e.last_forecast.value)} vs ${e.last_observed.year}</span>
    </div>
    <div class="sparkline" id="spark-${t}" aria-hidden="true"></div>
    <p class="caption">95 % interval: ${o(e.last_forecast.lower_95,e.digits)}\u2013${o(e.last_forecast.upper_95,e.digits)} ${l(e.unit)}</p>
  </a>`}function Qt(e){return`<li><a class="rank-item" href="#/explore/${e.code}">
    <span class="rank-number">${String(e.rank).padStart(2,"0")}</span>
    <span class="rank-name"><strong>${l(e.name)}</strong><span>${l(e.province)}${e.data_centers?` &middot; ${e.data_centers} data center${e.data_centers>1?"s":""} today`:""}</span></span>
    <span class="meter"><meter min="0" max="100" value="${e.score}" aria-label="Viability score out of 100">${o(e.score,1)}</meter><span>${o(e.score,1)}</span></span>
  </a></li>`}function ea(e){return`<article class="card domain-card reveal">
    <div class="card-head"><span class="domain-icon">${w(e.key)}</span><span class="pill">${e.weight} % weight</span></div>
    <h3 class="h3">${l(e.label)}</h3>
    <p>${l(e.description)}</p>
  </article>`}async function ta(e){let t=O(e),a=await M("/api/overview");if(!t())return;let s=a.figures;f(e,`
  <section class="hero" aria-labelledby="hero-title">
    <div class="container">
      <div class="hero-grid">
        <div class="hero-copy">
          <p class="eyebrow">Forecast your footprint</p>
          <h1 class="display" id="hero-title">Find where Spain&rsquo;s next <em>data center</em> belongs.</h1>
          <p class="hero-meta"><span>${o(s.municipalities)} municipalities</span><i aria-hidden="true"></i><span>Forecasts to ${a.headlines[0].last_forecast.year}</span></p>
          <p class="lead">RackCast scores every Spanish municipality on energy, connectivity, water, climate, land, natural risk, socioeconomics and the environment, then simulates what your data center would mean for each of them over its whole life.</p>
          <div class="hero-box" role="group" aria-label="Today at a glance">
            <div><strong>${l(a.best.name)}</strong><span>Most viable today &middot; ${o(a.best.score,1)}/100</span></div>
            <div><strong>${o(s.feasible_default)}</strong><span>Sites that fit 20 MW IT</span></div>
            <div><strong>${o(s.data_centers)}</strong><span>Data centers in Spain today</span></div>
          </div>
          <div class="actions">
            <a class="btn btn-primary" href="#/simulator">Run a simulation ${w("arrow")}</a>
            <a class="btn btn-outline" href="#/explore">Explore municipalities</a>
          </div>
        </div>
        <div class="hero-visual">${Jt()}</div>
      </div>
      <form class="configurator" id="configurator" aria-label="Size your data center">
        <div class="configurator-title"><strong>Size your data center</strong><span>All ${o(s.municipalities)} municipalities re-ranked in a tenth of a second.</span></div>
        <label class="field"><span class="field-label">IT power</span>
          <span class="input-unit"><input class="input" name="it_power_mw" type="number" min="0.5" max="1000" step="0.5" value="20" required><span>MW</span></span></label>
        <label class="field"><span class="field-label">Cooling</span>
          <select class="select" name="cooling_type">${Kt.map(n=>`<option value="${n}" ${n==="adiabatic"?"selected":""}>${n.charAt(0).toUpperCase()+n.slice(1)}</option>`).join("")}</select></label>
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
        ${G(o(s.municipalities),"Municipalities scored","Every municipality in Spain")}
        ${G(o(s.pipelines),"Open-data pipelines","Downloaded, cleaned and validated")}
        ${G(o(s.indicators),"Territorial indicators","In eight domains")}
        ${G(o(s.municipalities_with_data_centers),"Municipalities with a data center",`${o(s.data_centers)} facilities today (PeeringDB)`)}
        ${G(o(s.feasible_default),"Sites that fit 20 MW IT","Grid, water and latency checks")}
        ${G(o(s.forecasts),"Ten-year forecasts","Demand, price, emissions, population")}
      </div>
    </div>
  </section>

  <section class="section" aria-labelledby="map-title">
    <div class="container">
      <div class="section-head">
        <p class="eyebrow">Viability map</p>
        <h2 class="h2" id="map-title">Where a data center fits <em>today</em></h2>
        <p class="lead">Seventy percent suitability, scored indicator by indicator, and thirty percent market fit, learned from the municipalities that already host one.</p>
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
          <ol class="rank-list">${a.top.map(Qt).join("")}</ol>
          <a class="btn btn-outline btn-block" href="#/explore">Explore every municipality ${w("arrow")}</a>
        </div>
      </div>
    </div>
  </section>

  <section class="section section--alt" aria-labelledby="outlook-title">
    <div class="container">
      <div class="section-head section-head--split">
        <div class="stack">
          <p class="eyebrow">Outlook to ${a.headlines[0].last_forecast.year}</p>
          <h2 class="h2" id="outlook-title">The next <em>ten years</em></h2>
        </div>
        <a class="btn btn-outline" href="#/forecasts">All forecasts ${w("arrow")}</a>
      </div>
      <div class="grid grid-4">${a.headlines.map(Xt).join("")}</div>
    </div>
  </section>

  <section class="section" aria-labelledby="domains-title">
    <div class="container">
      <div class="section-head section-head--center">
        <p class="eyebrow">Methodology</p>
        <h2 class="h2" id="domains-title">Eight domains, <em>one score</em></h2>
        <p class="lead">Viability = ${Math.round(a.blend.suitability*100)} % suitability + ${Math.round(a.blend.market_fit*100)} % market fit. Suitability weighs eight domains; you can re-weigh them in the simulator.</p>
      </div>
      <div class="grid grid-4">${a.domains.map(ea).join("")}</div>
    </div>
  </section>

  <section class="cta-band" data-theme-invert aria-labelledby="cta-title">
    <div class="container">
      <p class="eyebrow">Scenario simulator</p>
      <h2 class="h2" id="cta-title">Size it. Place it. <em>Forecast it.</em></h2>
      <p class="lead">Describe your data center and see where it fits, what it takes from the territory and what it costs over its whole life.</p>
      <a class="btn btn-primary" href="#/simulator">Open the simulator ${w("arrow")}</a>
    </div>
  </section>`),p("#configurator",e).addEventListener("submit",n=>{n.preventDefault();let c=new FormData(n.currentTarget),r=new URLSearchParams([...c.entries()]).toString();location.hash=`#/simulator?${r}`}),a.headlines.forEach((n,c)=>it(p(`#spark-${c}`,e),n));let i=await M("/api/municipalities");t()&&V(p("#overview-map",e),{codes:i.map(n=>n.code),values:i.map(n=>n.score),highlight:a.best.code,onSelect:n=>{location.hash=`#/explore/${n}`}})}var We={};ee(We,{leave:()=>ga,render:()=>va});var b,L,v,he=null,aa={enough:"good",low:"good",limited:"warning",medium:"warning",insufficient:"critical",high:"critical"};function S(e,t=Be(e)){return`<span class="chip chip--${aa[e]||e||"warning"}">${l(t)}</span>`}function ut(e,t){return`${o(e)} ${t}${e===1?"":"s"}`}function vt(e){let t=e.defaults;return{center:{...t.center},assumptions:Object.fromEntries(e.assumptions.map(a=>[a.name,t.assumptions[a.name]])),weights:{...t.weights},suitability_weight:t.suitability_weight,start_year:t.start_year,exclude_high_regulatory_risk:t.exclude_high_regulatory_risk,municipality:null}}var Pe=new Map;function Re(e){let t=Number(e.min),a=Number(e.max);Pe.set(e.id,(Number(e.value)-t)/(a-t)*100);let s=document.getElementById("range-fills");s||(s=document.createElement("style"),s.id="range-fills",document.head.append(s)),s.textContent=[...Pe].map(([i,n])=>`#${CSS.escape(i)}{--fill:${n.toFixed(2)}%}`).join(`
`)}function gt(e,t){if(t==null)return"Auto";let a=e.step??1,s=a<.1?2:a<1?1:0;return A(e.percent?Number(t)*100:Number(t),e.percent?0:s,e.unit)}function bt(e,t,a){let s=`${a}-${e.name}`,i=`data-scope="${a}" data-name="${e.name}"`;if(e.control==="segmented")return`<div class="field"><span class="field-label" id="${s}-label">${l(e.label)}</span>
      <div class="segmented" role="group" aria-labelledby="${s}-label">${(e.options||[]).map(c=>`<button type="button" ${i} data-value="${c}" aria-pressed="${c===t}">${l(c)}</button>`).join("")}</div></div>`;if(e.control==="switch")return`<label class="switch"><span>${l(e.label)}</span><input type="checkbox" role="switch" ${i} ${t?"checked":""}></label>`;if(e.control==="range"){let c=e.percent?Math.round(Number(t)*100):Number(t),r=Number(e.range_max||e.max),d=e.range_max?`<span class="input-unit"><input class="input" type="number" id="${s}-number" ${i} data-kind="number" min="${e.min}" max="${e.max}" step="${e.step}" value="${c}" aria-label="${l(e.label)} (${l(e.unit)})"><span>${l(e.unit)}</span></span>`:"";return`<div class="field">
      <div class="field-label"><label for="${s}">${l(e.label)}</label>${e.range_max?"":`<output id="${s}-out" for="${s}">${gt(e,t)}</output>`}</div>
      ${d}
      <input class="range" type="range" id="${s}" ${i} data-kind="range" min="${e.min}" max="${r}" step="${e.step}" value="${Math.min(c,r)}">
    </div>`}let n=e.optional;return`<div class="field">
    <label class="field-label" for="${s}">${l(e.label)}</label>
    <span class="input-unit"><input class="input" type="number" id="${s}" ${i} data-kind="number" min="${e.min}" max="${e.max}" step="${e.step}"
      value="${t??""}" ${n?'placeholder="Auto"':"required"}><span>${l(e.unit||"")}</span></span>
    ${n?`<span class="field-hint">${l(e.hint||"Leave empty to derive it")}</span>`:""}
  </div>`}function Oe(e,t,a,s=!1){return`<details class="sim-group" ${s?"open":""} data-group="${e}">
    <summary>${l(t)}${w("chevron")}</summary>
    <div class="sim-group-body">${a}</div>
  </details>`}function sa(){let e=L.domains.map(a=>{let s=v.weights[a.key];return`<div class="field"><div class="field-label"><label for="w-${a.key}">${l(a.label)}</label><output id="w-${a.key}-out" for="w-${a.key}">${s}</output></div>
        <input class="range" type="range" id="w-${a.key}" data-scope="weights" data-name="${a.key}" data-kind="range" min="0" max="50" step="1" value="${s}"></div>`}).join(""),t=Math.round(v.suitability_weight*100);return`${e}
    <div class="field"><div class="field-label"><label for="blend">Suitability vs market fit</label><output id="blend-out" for="blend">${t} / ${100-t}</output></div>
      <input class="range" type="range" id="blend" data-scope="root" data-name="suitability_weight" data-kind="range" min="0" max="100" step="5" value="${t}"></div>
    <label class="switch"><span>Exclude a high regulatory or environmental risk</span><input type="checkbox" role="switch" data-scope="root" data-name="exclude_high_regulatory_risk" ${v.exclude_high_regulatory_risk?"checked":""}></label>`}function ia(){let[e,t]=L.start_years;return`${L.assumptions.map(a=>bt(a,v.assumptions[a.name],"assumptions")).join("")}
    <div class="field"><div class="field-label"><label for="start-year">First year of operation</label><output id="start-year-out" for="start-year">${v.start_year}</output></div>
      <input class="range" type="range" id="start-year" data-scope="root" data-name="start_year" data-kind="range" min="${e}" max="${t}" step="1" value="${v.start_year}"></div>
    <p class="caption">Water use by cooling type, solar and wind yields, the electricity tax and the jobs per MW keep their documented defaults.</p>`}function yt(){let e=L.groups.map((t,a)=>Oe(t.key,t.label,t.fields.map(s=>bt(s,v.center[s.name],"center")).join(""),a<2)).join("");f(p("#sim-form",b),`${e}${Oe("weights","Ranking weights",sa())}${Oe("assumptions","Assumptions",ia())}`),C(".range",b).forEach(t=>Re(t))}function $t(e,t){return e==="center"?L.groups.flatMap(a=>a.fields).find(a=>a.name===t):e==="assumptions"?L.assumptions.find(a=>a.name===t):null}function na(e){let{scope:t,name:a,kind:s}=e.dataset,i=$t(t,a);if(e.type==="checkbox")return e.checked;if(e.value==="")return null;let n=Number(e.value);return t==="root"&&a==="suitability_weight"&&(n/=100),i&&i.percent&&(n/=100),s==="number"&&i&&!i.optional&&Number.isNaN(n)?null:n}function ht(e,t,a){e==="center"?v.center[t]=a:e==="assumptions"?v.assumptions[t]=a:e==="weights"?v.weights[t]=a:t==="suitability_weight"||t==="start_year"?v[t]=Number(a):t==="exclude_high_regulatory_risk"&&(v[t]=!!a)}function ra(e,t){let{scope:a,name:s,kind:i}=e.dataset,n=$t(a,s),c=n&&n.percent?Math.round(Number(t)*100):t;C(`[data-scope="${a}"][data-name="${s}"]`,b).forEach(d=>{let u=d;u!==e&&(u.dataset.kind==="range"?(u.value=String(Math.min(Number(c),Number(u.max))),Re(u)):u.dataset.kind==="number"&&(u.value=c===null?"":String(c)))}),i==="range"&&Re(e);let r=b.querySelector(`#${e.id}-out`);r&&(s==="suitability_weight"?r.textContent=`${Math.round(Number(t)*100)} / ${100-Math.round(Number(t)*100)}`:r.textContent=n?gt(n,t):String(t))}function oa(){let e=p("#sim-form",b);e.addEventListener("input",t=>{let a=t.target;if(!(a instanceof HTMLInputElement)||!a.dataset.name)return;let s=na(a);ht(a.dataset.scope||"",a.dataset.name,s),ra(a,s),mt()}),e.addEventListener("click",t=>{let a=t.target instanceof Element?t.target.closest("button[data-value]"):null;if(!(a instanceof HTMLButtonElement))return;let{scope:s="",name:i="",value:n=""}=a.dataset;C(`button[data-name="${i}"]`,e).forEach(c=>c.setAttribute("aria-pressed",String(c===a))),ht(s,i,n),mt()}),p("#sim-reset",b).addEventListener("click",()=>{let t=v.municipality;v=vt(L),v.municipality=t,yt(),me()})}function qe(e,t){let a=p("#sim-status",b);a.dataset.state=e,p("span",a).textContent=t}function wt(){return{center:Object.fromEntries(Object.entries(v.center).filter(([,t])=>t!==null&&t!=="")),assumptions:v.assumptions,weights:v.weights,suitability_weight:v.suitability_weight,start_year:v.start_year,exclude_high_regulatory_risk:v.exclude_high_regulatory_risk,municipality:v.municipality,top:25}}async function me(e=null){he?.abort(),he=new AbortController,qe("busy","Updating");try{let t=e||await _e("/api/simulate",wt(),he.signal);p("#sim-error",b).classList.remove("is-visible"),qe("ready","Up to date"),ma(t)}catch(t){if(t instanceof Error&&t.name==="AbortError")return;let a=t instanceof B&&t.status===422;qe("error",a?"Check the inputs":"Not updated");let s=p("#sim-error",b);s.textContent=ca(t),s.classList.add("is-visible")}}function ca(e){if(!(e instanceof B))return"The simulation could not run. Is the server still running?";let t=e.message.replace(/\.+$/,"");return e.status===422?`Check the inputs: ${la(t)}.`:e.status===429?"Too many simulations in a short time: wait a moment, then change an input again.":`The simulation could not run: ${t}.`}var mt=De(me,280);function la(e){let t=[...L.groups.flatMap(s=>s.fields),...L.assumptions],a=Object.fromEntries(t.map(s=>[s.name,s.label]));return a.pue="PUE",e.replace(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b|\bpue\b/g,s=>a[s]||s.replace(/_/g," "))}function Fe(e){v.municipality=e,me()}function pe(e,t,a=""){return`<div class="card stat kpi"><span class="stat-label">${e}</span><span class="stat-value">${t}</span>${a?`<span class="stat-note">${a}</span>`:""}</div>`}function X(e,t,a){return`<div class="stat"><span class="stat-label">${e}</span><span class="stat-value">${t}</span><span class="stat-note">${a}</span></div>`}function da(e){return e.ranking.map(t=>`<tr data-code="${t.code}" aria-selected="${t.code===e.selected.code}" tabindex="0">
      <td class="num"><strong>${t.recommended_rank}</strong></td>
      <td><span class="table-name"><strong>${l(t.name)}</strong><span>${l(t.province)}</span></span></td>
      <td><span class="meter meter--table"><meter min="0" max="100" value="${t.viability_score}" aria-label="Viability score out of 100">${o(t.viability_score,1)}</meter><span>${o(t.viability_score,1)}</span></span></td>
      <td>${S(t.grid_status)}</td>
      <td>${S(t.water_risk)}</td>
      <td>${S(t.regulatory_risk)}</td>
      <td class="right num col-optional">${o(t.latency_ms,1)} ms</td>
      <td class="right num col-optional">${o(t.energy_share_of_municipal_pct,1)} %</td>
    </tr>`).join("")}function pa(e){return e.ranking.map(t=>`<li><button type="button" class="rank-card" data-code="${t.code}" aria-current="${t.code===e.selected.code}">
      <span class="rank-card-head"><span class="rank-card-rank num">${t.recommended_rank}</span>
        <span class="table-name"><strong>${l(t.name)}</strong><span>${l(t.province)}</span></span></span>
      <span class="rank-card-score"><span>Viability</span><span class="meter"><meter min="0" max="100" value="${t.viability_score}" aria-label="Viability score out of 100">${o(t.viability_score,1)}</meter><span>${o(t.viability_score,1)}</span></span></span>
      <span class="rank-card-checks"><span>Grid ${S(t.grid_status)}</span><span>Water ${S(t.water_risk)}</span><span>Regulatory ${S(t.regulatory_risk)}</span></span>
      <span class="rank-card-meta num">${o(t.latency_ms,1)} ms latency &middot; ${o(t.energy_share_of_municipal_pct,1)} % of the local electricity</span>
    </button></li>`).join("")}function ue(e,t,a){return`<div class="card stat check-card"><span class="stat-label">${e}</span><span>${t}</span><span class="stat-note">${a}</span></div>`}var ua={good:"Within range",warning:"Check",critical:"Out of range"};function ha(e){return`<div class="card-head"><div><h2 class="card-title">Design checks</h2><p class="caption">Racks, servers, rooms, tier, storage and computing, checked before any location</p></div></div>
    <div class="design-list">${e.map(a=>`<div class="design-row">
      <span class="design-label">${l(a.label)}</span>
      <span class="design-value num">${a.value===null?"\u2013":A(a.value,Number.isInteger(a.value)||a.value>=100?0:a.value>=10?1:2,a.unit)}</span>
      ${a.status==="info"?'<span class="design-chip-placeholder" aria-hidden="true"></span>':S(a.status,ua[a.status])}
      <span class="design-note">${l(a.note)}</span>
    </div>`).join("")}</div>`}function R(e,t){return`<div class="stat"><span class="stat-label">${e}</span><span class="stat-value stat-value--md">${t}</span></div>`}function ma(e){let t=e.balance,a=e.selected,s=a.row,i=a.summary,n=a.outlook.year.length,c=e.assumptions;f(p("#sim-kpis",b),[X("Consumption",te(t.energy_mwh),"Per year"),X("Peak power",A(t.peak_mw,1,"MW"),"IT power \xD7 PUE"),X("From the grid",te(t.grid_energy_mwh),t.own_generation_mwh?`${te(t.own_generation_mwh)} on site`:"No own generation"),X("Water",A(t.water_m3/1e3,1,"k m\xB3"),`Per year, WUE ${o(t.wue_l_per_kwh,2)}`),X("Investment",I(t.investment_eur),`${I(t.revenue_eur)} rent a year`)].join("")),f(p("#sim-design",b),ha(e.design)),f(p("#sim-feasible",b),`<strong>${o(e.feasible)}</strong> of ${o(e.total)} municipalities pass the checks: enough grid capacity within 25 km, a round-trip latency within the maximum and no high water risk${v.exclude_high_regulatory_risk?", and no high regulatory risk":""}.`);let r=document.activeElement,d=r instanceof HTMLElement&&r.dataset.code&&r.closest("#sim-ranking")?`${r.tagName.toLowerCase()}[data-code="${r.dataset.code}"]`:null;f(p("#sim-table tbody",b),da(e)),f(p("#sim-cards",b),pa(e));let u=d?b.querySelector(`#sim-ranking ${d}`):null;u instanceof HTMLElement&&u.focus({preventScroll:!0});let g=[],k=[],m=[];e.map.codes.forEach((y,T)=>{e.map.feasible[T]?(g.push(y),k.push(e.map.score[T])):m.push(y)}),V(p("#sim-map",b),{codes:g,values:k,muted:m,highlight:a.code,onSelect:Fe}),f(p("#sim-selected",b),`
    <div class="selected-head">
      <div class="stack stack--sm">
        <p class="eyebrow">Impact at</p>
        <h2 class="h2">${l(a.name)}</h2>
        <div class="row"><span class="pill">${s.feasible?"Passes the checks":"Fails a check"}</span><span class="muted">${l(a.province)} &middot; ${l(a.region)} &middot; ${l(ft(i.electricity_system))}</span></div>
      </div>
      <a class="btn btn-outline" href="#/explore/${a.code}">Municipality profile ${w("arrow")}</a>
    </div>
    <div class="grid grid-4" id="sim-checks">
      ${ue("Grid connection",S(s.grid_status),`${o(s.grid_capacity_mw)} MW usual connection within 25 km, for a ${o(t.peak_mw,1)} MW peak; ${s.dual_feed?"two independent feeds possible":"a single feed only"}`)}
      ${ue("Water risk",S(s.water_risk),`${o(s.water_share_of_municipal_use_pct,1)} % of the municipal water use; ${ut(s.water_risk_points,"risk point")}`)}
      ${ue("Regulatory risk",S(s.regulatory_risk),`${ut(s.regulatory_risk_points,"risk point")} from protected areas, floods and earthquakes`)}
      ${ue("Connectivity",s.latency_ok?S("good","Within reach"):S("critical","Too far"),`${o(s.latency_ms,1)} ms round trip to a major hub; ${s.operators_ok?"enough":"fewer than required"} network operators within 50 km`)}
    </div>
    <div class="grid grid-4" id="sim-money">
      ${pe("Municipal electricity",A(s.energy_share_of_municipal_pct,1,"%"),`${o(s.energy_share_of_region_pct,2)} % of the region's demand`)}
      ${pe("Operating cost, first year",I(a.outlook.operating_cost_eur[0]),`${I(i.operating_cost_total_eur)} over ${n} years`)}
      ${pe("Return on investment",A(i.roi_pct,1,"%"),i.payback_year?`Paid back in ${i.payback_year}`:"Not paid back in its life")}
      ${pe("Net present value",I(i.npv_eur),`At a ${o(c.discount_rate_pct,1)} % discount rate`)}
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h3 class="card-title">Operating cost and revenue</h3><p class="caption">Million EUR per year, with the 80 % range of the electricity price forecast</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-2"></i>Operating cost</span><span class="legend-swatch"><i class="swatch-series-1"></i>Revenue</span></div>
        <div class="chart" id="cost-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h3 class="card-title">Emissions</h3><p class="caption">t CO2-eq per year from the forecast carbon intensity of the ${l(ft(i.electricity_system).toLowerCase())}</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-2"></i>Carbon footprint (after renewable purchases)</span><span class="legend-swatch"><i class="swatch-series-1"></i>Indirect emissions (all grid energy)</span></div>
        <div class="chart" id="emissions-chart"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-head"><div><h3 class="card-title">Territorial impact</h3><p class="caption">Jobs, investment, land, water and carbon over the data center's life</p></div></div>
      <div class="grid grid-4">
        ${R("Direct jobs",o(s.direct_jobs))}
        ${R("Indirect and induced jobs",o(s.indirect_jobs))}
        ${R("Jobs per 1,000 inhabitants",o(s.jobs_per_1000_inhabitants,1))}
        ${R("Induced investment",I(s.induced_investment_eur))}
        ${R("Local spending vs municipal income",A(s.local_spending_share_of_income_pct,2,"%"))}
        ${R("Vacant urban land used",A(s.land_share_of_vacant_pct,1,"%"))}
        ${R("Land at cadastral value",I(s.land_cost_eur))}
        ${R(`Carbon footprint, ${n} years`,A(i.carbon_footprint_total_t,0,"t"))}
      </div>
      <p class="caption" id="sim-impact-note">Indirect jobs from ${o(c.local_jobs_per_mw,2)} local jobs per MW; induced investment ${o(c.local_spending_share*100)} % of the investment; electricity cost = grid energy \xD7 (forecast price + ${o(c.access_toll_eur_mwh)} EUR/MWh tolls) \xD7 (1 + ${o(c.electricity_tax_pct,2)} % electricity tax); IP transit ${I(t.network_cost_eur)} a year for a ${o(Number(v.center.traffic_peak_gbps))} Gbps peak (${o(t.data_transferred_pb,0)} PB a year at the average traffic). Years after the forecast horizon keep its last value.</p>
    </div>`),tt(p("#cost-chart",b),a.outlook),at(p("#emissions-chart",b),a.outlook)}var fa={PEN:"Peninsular system","04":"Balearic system","05":"Canary system",18:"Ceuta system",19:"Melilla system"};function ft(e){return fa[e]||e}async function va(e,t,a){let s=O(e),i=await M("/api/simulator/schema");if(!s())return;b=e,L=i,v=vt(L);for(let[c,r]of a.entries())c==="municipality"?v.municipality=r:c in v.center&&(v.center[c]=Number.isNaN(Number(r))?r:Number(r));let n=null;try{n=await _e("/api/simulate",wt())}catch{}s()&&(f(b,`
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
    </section>`),yt(),oa(),p("#sim-ranking",b).addEventListener("click",c=>{let r=c.target instanceof Element?c.target.closest("[data-code]"):null;r instanceof HTMLElement&&r.dataset.code&&Fe(r.dataset.code)}),p("#sim-table",b).addEventListener("keydown",c=>{let r=c.target instanceof Element?c.target.closest("tr[data-code]"):null;r instanceof HTMLElement&&r.dataset.code&&(c.key==="Enter"||c.key===" ")&&(c.preventDefault(),Fe(r.dataset.code))}),await me(n))}function ga(){he?.abort(),Pe.clear(),document.getElementById("range-fills")?.remove()}var ve={overview:ze,explore:Te,simulator:We,forecasts:je},H=p("#main"),Z=null,fe=0;function ba(e=location.hash){let[t,a=""]=e.replace(/^#\/?/,"").split("?"),[s,...i]=t.split("/").filter(Boolean);return{page:ve[s]?s:"overview",params:i,query:new URLSearchParams(a)}}function ya(e){C(".nav a").forEach(t=>{t.dataset.route===e?t.setAttribute("aria-current","page"):t.removeAttribute("aria-current")})}function Q(){p("#nav").classList.remove("is-open");let e=p("#menu-toggle");e.setAttribute("aria-expanded","false"),e.setAttribute("aria-label","Open the menu")}var $a=`<div class="page-loading" role="status" aria-live="polite">
  <section class="page-head"><div class="container">
    <div class="skeleton skeleton--eyebrow"></div>
    <div class="skeleton skeleton--title"></div>
    <div class="skeleton skeleton--lead"></div>
  </div></section>
  <section class="page-body"><div class="container grid grid-3">
    <div class="skeleton skeleton--card"></div><div class="skeleton skeleton--card"></div><div class="skeleton skeleton--card"></div>
  </div></section>
  <span class="visually-hidden">Loading</span>
</div>`;async function kt(){let{page:e,params:t,query:a}=ba(),s=++fe,i=Z&&Z.name===e?ve[e].update:void 0;if(i){i(t,a);return}Z&&ve[Z.name].leave?.(),U(),Q(),ya(e),Z={name:e},f(H,$a),H.dataset.view=String(s),H.setAttribute("aria-busy","true"),window.scrollTo({top:0,behavior:"instant"});try{if(await ve[e].render(H,t,a),s!==fe)return;Ke(),He(H)}catch(n){if(s!==fe)return;console.error(n),f(H,F(n)),Z=null}finally{s===fe&&H.removeAttribute("aria-busy")}}document.addEventListener("click",e=>{let t=e.target instanceof Element?e.target.closest('a[href^="#/"]'):null;if(!t||e.defaultPrevented||e.metaKey||e.ctrlKey||e.shiftKey)return;let a=t.getAttribute("href"),s=location.hash||"#/";(a===s||a==="#/"&&s==="#")&&(e.preventDefault(),Q(),window.scrollTo({top:0,behavior:"smooth"}))});function wa(){let e=p("#menu-toggle");e.addEventListener("click",()=>{let t=!p("#nav").classList.contains("is-open");p("#nav").classList.toggle("is-open",t),e.setAttribute("aria-expanded",String(t)),e.setAttribute("aria-label",t?"Close the menu":"Open the menu")}),C(".nav a").forEach(t=>t.addEventListener("click",Q)),document.addEventListener("keydown",t=>{t.key==="Escape"&&p("#nav").classList.contains("is-open")&&(Q(),e.focus())}),document.addEventListener("click",t=>{let a=t.target instanceof Element&&t.target.closest("#nav, #menu-toggle");p("#nav").classList.contains("is-open")&&!a&&Q()})}Ze();wa();window.addEventListener("hashchange",kt);kt();export{ba as parseHash};
//# sourceMappingURL=app-TLG5VU3L.js.map
