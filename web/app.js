"use strict";

const INR = new Intl.NumberFormat("en-IN", { style:"currency", currency:"INR", maximumFractionDigits:0 });
const NUMBER = new Intl.NumberFormat("en-IN", { maximumFractionDigits:0 });
const PERCENT = value => `${Number(value).toFixed(2)}%`;
const form = document.querySelector("#scenario-form");
const runButton = document.querySelector("#run-button");
const message = document.querySelector("#form-message");
const compareButton = document.querySelector("#compare-button");
const sensitivityButton = document.querySelector("#sensitivity-button");
const exportButton = document.querySelector("#export-button");
const savedForm = document.querySelector("#saved-scenario-form");
const savedMessage = document.querySelector("#saved-message");
const savedList = document.querySelector("#saved-scenarios-list");
const savedSearchInput = document.querySelector("#saved-search-input");
const savedPreviousButton = document.querySelector("#saved-previous");
const savedNextButton = document.querySelector("#saved-next");
const saveCopyButton = document.querySelector("#save-copy-button");
const advancedMessage = document.querySelector("#advanced-message");
let lastResult = null;
let selectedScenarioId = null;
let savedPage = 0;
let savedSearchTimer = null;
const SAVED_PAGE_SIZE = 10;
const authScreen = document.querySelector("#auth-screen");
const loginForm = document.querySelector("#login-form");
const loginMessage = document.querySelector("#login-message");
const loginButton = document.querySelector("#login-button");
const adminUsersPanel = document.querySelector("#admin-users-panel");
const createUserForm = document.querySelector("#create-user-form");
const userAdminMessage = document.querySelector("#user-admin-message");
const usersBody = document.querySelector("#users-body");
const resetPasswordDialog = document.querySelector("#reset-password-dialog");
const resetPasswordForm = document.querySelector("#reset-password-form");
let csrfToken = "";
let currentUser = null;

async function apiFetch(path, options={}) {
  const headers = new Headers(options.headers || {});
  const method = (options.method || "GET").toUpperCase();
  if(["POST","PUT","PATCH","DELETE"].includes(method) && csrfToken && path !== "/api/auth/login") {
    headers.set("X-CSRF-Token",csrfToken);
  }
  const response=await window.fetch(path,{
    ...options,
    headers,
    credentials:"same-origin",
  });
  if(response.status===401 && path!=="/api/auth/me" && path!=="/api/auth/login") {
    showLoginScreen("Your session has expired. Sign in again to continue.");
  }
  return response;
}

function setLoginMessage(value,state="") {
  loginMessage.textContent=value;
  loginMessage.className=state ? "form-message "+state : "form-message";
}

function showAuthenticatedWorkspace(user) {
  currentUser=user;
  authScreen.hidden=true;
  document.querySelector(".app-shell").hidden=false;
  document.getElementById("account-label").textContent=user.username+" · "+user.role.toUpperCase();
  adminUsersPanel.hidden=user.role!=="admin";
  savedForm.hidden=user.role==="viewer";
  loadSavedScenarios();
  if(user.role==="admin") loadAdminUsers();
}

function showLoginScreen(message="Please sign in to continue.") {
  currentUser=null;
  csrfToken="";
  document.querySelector(".app-shell").hidden=true;
  authScreen.hidden=false;
  setLoginMessage(message);
}

async function initializeAuth() {
  try {
    const response=await apiFetch("/api/auth/me");
    if(!response.ok) {
      showLoginScreen();
      return;
    }
    const data=await response.json();
    csrfToken=data.csrf_token;
    showAuthenticatedWorkspace(data.user);
  } catch(error) {
    showLoginScreen("The EASE service is unavailable. Check the server and try again.");
  }
}

async function submitLogin(event) {
  event.preventDefault();
  loginButton.disabled=true;
  setLoginMessage("Signing in…");
  try {
    const data=Object.fromEntries(new FormData(loginForm).entries());
    const response=await apiFetch("/api/auth/login",{
      method:"POST",
      headers:{"Content-Type":"application/json","Accept":"application/json"},
      body:JSON.stringify(data),
    });
    const payload=await response.json();
    if(!response.ok) throw new Error(payload.error || "Sign-in failed.");
    csrfToken=payload.csrf_token;
    loginForm.elements.namedItem("password").value="";
    showAuthenticatedWorkspace(payload.user);
  } catch(error) {
    setLoginMessage(error instanceof Error?error.message:"Unable to sign in.","error");
  } finally {
    loginButton.disabled=false;
  }
}

async function signOut() {
  const button=document.getElementById("logout-button");
  button.disabled=true;
  try {
    const response=await apiFetch("/api/auth/logout",{method:"POST"});
    if(!response.ok) throw new Error("Unable to sign out. Refresh the page and retry.");
    showLoginScreen("You have signed out.");
  } catch(error) {
    setSavedMessage(error instanceof Error?error.message:"Unable to sign out.","error");
  } finally {
    button.disabled=false;
  }
}

loginForm.addEventListener("submit",submitLogin);
document.getElementById("logout-button").addEventListener("click",signOut);

function valueOf(formData,name) {
  const value = Number(formData.get(name));
  if (!Number.isFinite(value)) throw new Error(`Enter a valid value for ${name.replaceAll("_"," ")}.`);
  return value;
}
function readScenario() {
  const data = new FormData(form);
  return {
    population:valueOf(data,"population"), mean_income:valueOf(data,"mean_income"),
    income_std_dev:valueOf(data,"income_std_dev"), poverty_line:valueOf(data,"poverty_line"),
    transfer_per_household:valueOf(data,"transfer_per_household"),
    take_up_rate:valueOf(data,"take_up_rate")/100,
    eligible_share:valueOf(data,"eligible_share")/100,
    administration_rate:valueOf(data,"administration_rate")/100,
    fixed_admin_cost:valueOf(data,"fixed_admin_cost"), replications:valueOf(data,"replications"),
    income_volatility:valueOf(data,"income_volatility")/100,
    uptake_concentration:valueOf(data,"uptake_concentration"), seed:valueOf(data,"seed"),
  };
}
function formatMoney(value) {
  return value==null || !Number.isFinite(value) ? "Not measurable" : INR.format(value);
}
function formatCount(value) {
  return value==null || !Number.isFinite(value) ? "—" : NUMBER.format(Math.round(value));
}
function setText(id,value) { document.getElementById(id).textContent=value; }
function svgNode(name,attributes={},text="") {
  const node=document.createElementNS("http://www.w3.org/2000/svg",name);
  for (const [key,value] of Object.entries(attributes)) node.setAttribute(key,String(value));
  if (text) node.textContent=text;
  return node;
}
function renderPovertyChart(baseline,intervention) {
  const svg=document.getElementById("poverty-chart"); svg.replaceChildren();
  const maxValue=Math.max(5,baseline*1.18,intervention*1.18);
  const chartTop=20,chartBottom=205,chartHeight=chartBottom-chartTop,barWidth=76;
  for(let tick=0;tick<=4;tick+=1) {
    const value=(maxValue/4)*tick,y=chartBottom-(value/maxValue)*chartHeight;
    svg.append(svgNode("line",{x1:70,y1:y,x2:565,y2:y,stroke:"#33435a","stroke-width":1,"stroke-dasharray":"3 5"}));
    svg.append(svgNode("text",{x:59,y:y+3,"text-anchor":"end",fill:"#8192a9","font-size":9},value.toFixed(0)));
  }
  const bars=[
    {x:168,value:baseline,color:"#8cafff",label:"Baseline"},
    {x:365,value:intervention,color:"#5dcba4",label:"Intervention"},
  ];
  for(const bar of bars) {
    const height=(bar.value/maxValue)*chartHeight,y=chartBottom-height;
    svg.append(svgNode("rect",{x:bar.x,y,width:barWidth,height,rx:6,fill:bar.color,opacity:.88}));
    svg.append(svgNode("text",{x:bar.x+barWidth/2,y:Math.max(13,y-10),"text-anchor":"middle",fill:"#e6effa","font-size":12,"font-weight":700},`${bar.value.toFixed(2)}%`));
    svg.append(svgNode("text",{x:bar.x+barWidth/2,y:225,"text-anchor":"middle",fill:"#a5b4c8","font-size":10},bar.label));
  }
}
function renderRangeChart(stat) {
  const svg=document.getElementById("range-chart"); svg.replaceChildren();
  const left=36,right=464,width=right-left,minValue=Math.min(0,stat.p05),maxValue=Math.max(1,stat.p95);
  const span=Math.max(1,maxValue-minValue),x=value=>left+((value-minValue)/span)*width;
  svg.append(svgNode("line",{x1:left,y1:48,x2:right,y2:48,stroke:"#33435a","stroke-width":3,"stroke-linecap":"round"}));
  svg.append(svgNode("line",{x1:x(stat.p05),y1:48,x2:x(stat.p95),y2:48,stroke:"#5dcba4","stroke-width":8,"stroke-linecap":"round"}));
  svg.append(svgNode("line",{x1:x(stat.median),y1:32,x2:x(stat.median),y2:64,stroke:"#e7f4ee","stroke-width":2}));
  svg.append(svgNode("circle",{cx:x(stat.median),cy:48,r:5,fill:"#dff8ec",stroke:"#193e35","stroke-width":2}));
  svg.append(svgNode("text",{x:x(stat.p05),y:82,"text-anchor":"middle",fill:"#8ea1b8","font-size":9},`${stat.p05.toFixed(2)} pp`));
  svg.append(svgNode("text",{x:x(stat.p95),y:82,"text-anchor":"middle",fill:"#8ea1b8","font-size":9},`${stat.p95.toFixed(2)} pp`));
  svg.append(svgNode("text",{x:x(stat.median),y:19,"text-anchor":"middle",fill:"#dce9f7","font-size":9},"Median"));
}
function renderResults(result) {
  const summary=result.summary;
  const baseline=summary.baseline.poverty_rate_pct.mean;
  const intervention=summary.intervention.poverty_rate_pct.mean;
  const reduction=summary.impact.poverty_reduction_pp.mean;
  setText("kpi-baseline",PERCENT(baseline));
  setText("kpi-post",PERCENT(intervention));
  setText("kpi-impact",`${reduction.toFixed(2)} pp`);
  setText("kpi-cost",formatMoney(summary.impact.public_cost.mean));
  setText("range-median",`${summary.impact.poverty_reduction_pp.median.toFixed(2)} pp`);
  setText("people-lifted",formatCount(summary.impact.people_lifted.mean));
  setText("cost-efficiency",summary.efficiency.cost_per_inr_poverty_gap_closed==null
    ? "Not measurable" : `${summary.efficiency.cost_per_inr_poverty_gap_closed.toFixed(2)} : 1`);
  setText("take-up",PERCENT(summary.impact.take_up_rate_pct.mean));
  setText("severity-reduction",summary.impact.poverty_severity_reduction_pp.mean.toFixed(3)+" pp");
  setText("poor-coverage",PERCENT(summary.impact.eligible_poor_coverage_pct.mean));
  exportButton.disabled = false;
  setText("run-badge",`${result.metadata.replications.toLocaleString("en-IN")} RUNS · COMPLETE`);
  document.getElementById("run-badge").classList.add("complete");
  renderPovertyChart(baseline,intervention);
  renderRangeChart(summary.impact.poverty_reduction_pp);
  const uncertainty=summary.impact.poverty_reduction_pp;
  setText("chart-insight",`The model estimates a ${reduction.toFixed(2)} percentage-point average reduction in poverty headcount. `+
    `The central 90% scenario range is ${uncertainty.p05.toFixed(2)} to ${uncertainty.p95.toFixed(2)} percentage points.`);
  message.textContent=`Simulation complete · seed ${result.metadata.seed} · ${result.metadata.replications.toLocaleString("en-IN")} replications.`;
  message.className="form-message success";
}
async function runSimulation(event) {
  if(event) event.preventDefault();
  runButton.disabled=true; runButton.textContent="Running simulation…";
  message.textContent="Evaluating scenario and uncertainty…"; message.className="form-message";
  document.getElementById("run-badge").textContent="RUNNING";
  try {
    const scenario=readScenario();
    const response=await apiFetch("/api/simulate",{
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(scenario),
    });
    const result=await response.json();
    if(!response.ok) throw new Error(result.error || "Simulation request failed.");
    lastResult = result;
    renderResults(result);
  } catch(error) {
    message.textContent=error instanceof Error ? error.message : "Unable to complete the simulation.";
    message.className="form-message error";
    document.getElementById("run-badge").textContent="RUN FAILED";
  } finally {
    runButton.disabled=false;
    runButton.innerHTML='<span class="button-icon" aria-hidden="true">↗</span> Run simulation';
  }
}
form.addEventListener("submit",runSimulation);
form.addEventListener("reset",()=>{window.setTimeout(()=>runSimulation(),0);});
runSimulation();


function postAnalysis(path,payload) {
  return apiFetch(path,{
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body:JSON.stringify(payload),
  }).then(async response=>{
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || "Analysis request failed.");
    return data;
  });
}

function formatCost(value) {
  return value==null || !Number.isFinite(value) ? "—" : INR.format(value);
}
function appendCell(row,value,emphasis=false) {
  const cell=document.createElement("td");
  cell.textContent=String(value);
  if(emphasis) cell.className="frontier-cell";
  row.append(cell);
}

async function runComparison() {
  compareButton.disabled=true;
  advancedMessage.textContent="Comparing universal, bottom-40%, and bottom-20% eligibility designs…";
  advancedMessage.className="form-message";
  try {
    const base=readScenario();
    const variants=[
      {name:"Universal coverage",eligible_share:1},
      {name:"Bottom 40% targeting",eligible_share:0.4},
      {name:"Bottom 20% targeting",eligible_share:0.2},
    ].map(item=>({
      name:item.name,
      scenario:{...base,eligible_share:item.eligible_share},
    }));
    const result=await postAnalysis("/api/compare",{scenarios:variants});
    const frontier=new Set(result.pareto_frontier);
    const body=document.getElementById("comparison-body");
    body.replaceChildren();
    for(const item of result.results) {
      const row=document.createElement("tr");
      appendCell(row,item.name);
      appendCell(row,(item.scenario.eligible_share*100).toFixed(0)+"%");
      appendCell(row,item.metrics.poverty_reduction_pp.toFixed(2)+" pp");
      appendCell(row,formatCost(item.metrics.public_cost));
      appendCell(row,formatCost(item.metrics.cost_per_person_lifted));
      appendCell(row,frontier.has(item.name)?"Efficient":"—",frontier.has(item.name));
      body.append(row);
    }
    document.getElementById("frontier-badge").textContent=frontier.size+" FRONTIER OPTIONS";
    document.getElementById("comparison-output").hidden=false;
    document.getElementById("sensitivity-output").hidden=true;
    advancedMessage.textContent="Policy comparison complete. The frontier is based on modelled mean cost and mean poverty reduction.";
    advancedMessage.className="form-message success";
  } catch(error) {
    advancedMessage.textContent=error instanceof Error?error.message:"Unable to compare policy designs.";
    advancedMessage.className="form-message error";
  } finally {
    compareButton.disabled=false;
  }
}

async function runSensitivity() {
  sensitivityButton.disabled=true;
  advancedMessage.textContent="Running transfer-size sensitivity analysis…";
  advancedMessage.className="form-message";
  try {
    const base=readScenario();
    const center=base.transfer_per_household;
    let low,high;
    if(center===0) {
      low=0;
      high=5000;
    } else {
      low=center*0.5;
      high=Math.min(1000000000000,center*1.5);
      if(high-low<4) {
        low=Math.max(0,center-2);
        high=Math.min(1000000000000,center+2);
      }
    }
    const values=Array.from({length:5},(_,i)=>low+(high-low)*i/4);
    const result=await postAnalysis("/api/sensitivity",{
      scenario:base,
      parameter:"transfer_per_household",
      values,
    });
    const body=document.getElementById("sensitivity-body");
    body.replaceChildren();
    for(const item of result.results) {
      const row=document.createElement("tr");
      appendCell(row,formatCost(item.value));
      appendCell(row,item.poverty_reduction_pp.toFixed(2)+" pp");
      appendCell(row,item.poverty_severity_reduction_pp.toFixed(3)+" pp");
      appendCell(row,formatCount(item.people_lifted));
      appendCell(row,formatCost(item.public_cost));
      body.append(row);
    }
    document.getElementById("sensitivity-output").hidden=false;
    document.getElementById("comparison-output").hidden=true;
    advancedMessage.textContent="Sensitivity analysis complete. The random seed and all non-transfer inputs were held constant.";
    advancedMessage.className="form-message success";
  } catch(error) {
    advancedMessage.textContent=error instanceof Error?error.message:"Unable to run sensitivity analysis.";
    advancedMessage.className="form-message error";
  } finally {
    sensitivityButton.disabled=false;
  }
}

function exportLatestResult() {
  if(!lastResult) return;
  const blob=new Blob([JSON.stringify(lastResult,null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob);
  const link=document.createElement("a");
  link.href=url;
  link.download="ease-simulation-seed-"+lastResult.metadata.seed+".json";
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}



function setUserAdminMessage(value,state="") {
  userAdminMessage.textContent=value;
  userAdminMessage.className=state ? "form-message "+state : "form-message";
}

async function loadAdminUsers() {
  try {
    const response=await apiFetch("/api/users");
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || "Unable to load user accounts.");
    renderAdminUsers(data.users);
  } catch(error) {
    setUserAdminMessage(error instanceof Error?error.message:"Unable to load user accounts.","error");
  }
}

function renderAdminUsers(users) {
  usersBody.replaceChildren();
  setText("user-count",users.length+" USERS");
  for(const user of users) {
    const row=document.createElement("tr");
    const name=document.createElement("td");
    name.textContent=user.username;
    const roleCell=document.createElement("td");
    const role=document.createElement("select");
    role.setAttribute("aria-label","Role for "+user.username);
    for(const value of ["admin","analyst","viewer"]) {
      const option=document.createElement("option");
      option.value=value;
      option.textContent=value.charAt(0).toUpperCase()+value.slice(1);
      role.append(option);
    }
    role.value=user.role;
    role.disabled=!user.is_active;
    role.addEventListener("change",()=>updateUser(user.id,{role:role.value}));
    roleCell.append(role);
    const status=document.createElement("td");
    status.textContent=user.is_active ? "Active" : "Disabled";
    const actionCell=document.createElement("td");
    const action=document.createElement("button");
    action.type="button";
    action.className=user.is_active ? "danger-button" : "secondary-button";
    action.textContent=user.is_active ? "Disable" : "Reactivate";
    action.disabled=user.id===currentUser.id;
    action.addEventListener("click",()=>updateUser(user.id,{is_active:!user.is_active}));
    actionCell.append(action);
    const resetButton=document.createElement("button");
    resetButton.type="button";
    resetButton.className="secondary-button";
    resetButton.textContent="Reset password";
    resetButton.addEventListener("click",()=>{
      resetPasswordForm.elements.namedItem("user_id").value=String(user.id);
      resetPasswordForm.elements.namedItem("password").value="";
      resetPasswordDialog.showModal();
    });
    actionCell.append(resetButton);
    row.append(name,roleCell,status,actionCell);
    usersBody.append(row);
  }
}

async function updateUser(userId,changes) {
  const isSelf=userId===currentUser?.id;
  try {
    const response=await apiFetch("/api/users/"+userId,{
      method:"PUT",
      headers:{"Content-Type":"application/json","Accept":"application/json"},
      body:JSON.stringify(changes),
    });
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || "Unable to update account.");
    if(isSelf && data.reauthentication_required) {
      showLoginScreen("Your account changed. Sign in again to continue.");
      return true;
    }
    setUserAdminMessage("Account updated.","success");
    await loadAdminUsers();
    return true;
  } catch(error) {
    setUserAdminMessage(error instanceof Error?error.message:"Unable to update account.","error");
    await loadAdminUsers();
    return false;
  }
}

async function createUser(event) {
  event.preventDefault();
  const button=document.getElementById("create-user-button");
  button.disabled=true;
  setUserAdminMessage("Creating account…");
  try {
    const payload=Object.fromEntries(new FormData(createUserForm).entries());
    const response=await apiFetch("/api/users",{
      method:"POST",
      headers:{"Content-Type":"application/json","Accept":"application/json"},
      body:JSON.stringify(payload),
    });
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || "Unable to create account.");
    createUserForm.reset();
    setUserAdminMessage("Account "+data.user.username+" created. Share its initial password securely.","success");
    await loadAdminUsers();
  } catch(error) {
    setUserAdminMessage(error instanceof Error?error.message:"Unable to create account.","error");
  } finally {
    button.disabled=false;
  }
}

createUserForm.addEventListener("submit",createUser);


resetPasswordForm.addEventListener("submit",async event=>{
  event.preventDefault();
  const userId=Number(resetPasswordForm.elements.namedItem("user_id").value);
  const password=resetPasswordForm.elements.namedItem("password").value;
  const button=document.getElementById("confirm-password-reset");
  button.disabled=true;
  try {
    const updated=await updateUser(userId,{password});
    if(updated) {
      resetPasswordDialog.close();
      resetPasswordForm.reset();
    }
  } finally {
    button.disabled=false;
  }
});
document.getElementById("cancel-password-reset").addEventListener("click",()=>{
  resetPasswordDialog.close();
  resetPasswordForm.reset();
});

function setSavedMessage(text, state="") {
  savedMessage.textContent = text;
  savedMessage.className = state ? "form-message "+state : "form-message";
}

function showRequestError(data, fallback) {
  return data && typeof data.error === "string" ? data.error : fallback;
}

async function loadSavedScenarios() {
  const parameters = new URLSearchParams({
    limit: String(SAVED_PAGE_SIZE),
    offset: String(savedPage*SAVED_PAGE_SIZE),
    q: savedSearchInput.value.trim(),
  });
  savedList.replaceChildren();
  const loading = document.createElement("p");
  loading.className = "saved-empty";
  loading.textContent = "Loading saved scenarios…";
  savedList.append(loading);
  try {
    const response = await apiFetch("/api/scenarios?"+parameters.toString(), {headers:{"Accept":"application/json"}});
    const data = await response.json();
    if(!response.ok) throw new Error(showRequestError(data,"Unable to load saved scenarios."));
    renderSavedScenarios(data);
  } catch(error) {
    savedList.replaceChildren();
    const failure = document.createElement("p");
    failure.className = "saved-empty error-text";
    failure.textContent = error instanceof Error ? error.message : "Unable to load saved scenarios.";
    savedList.append(failure);
  }
}

function renderSavedScenarios(data) {
  savedList.replaceChildren();
  setText("saved-count", data.total+" SAVED");
  setText("saved-total", data.total+" result"+(data.total===1?"":"s"));
  const pageCount = Math.max(1,Math.ceil(data.total/SAVED_PAGE_SIZE));
  setText("saved-page-label","Page "+(savedPage+1)+" of "+pageCount);
  savedPreviousButton.disabled = savedPage===0;
  savedNextButton.disabled = (savedPage+1)*SAVED_PAGE_SIZE>=data.total;

  if(data.items.length===0) {
    const empty=document.createElement("p");
    empty.className="saved-empty";
    empty.textContent=data.query ? "No saved scenarios match this search." : "No saved scenarios yet. Save your first policy design above.";
    savedList.append(empty);
    return;
  }

  for(const record of data.items) {
    const item=document.createElement("article");
    item.className="saved-item";
    const details=document.createElement("div");
    details.className="saved-item-details";
    const title=document.createElement("h3");
    title.textContent=record.name;
    const note=document.createElement("p");
    note.textContent=record.notes || "No notes";
    const meta=document.createElement("small");
    const date=new Date(record.updated_at);
    meta.textContent="Updated "+(Number.isNaN(date.getTime()) ? record.updated_at : date.toLocaleString("en-IN"));
    details.append(title,note,meta);

    const controls=document.createElement("div");
    controls.className="saved-item-actions";
    const loadButton=document.createElement("button");
    loadButton.className="secondary-button";
    loadButton.type="button";
    loadButton.textContent="Load";
    loadButton.setAttribute("aria-label","Load "+record.name);
    loadButton.addEventListener("click",()=>applySavedScenario(record));
    controls.append(loadButton);
    if(currentUser.role!=="viewer") {
      const deleteButton=document.createElement("button");
      deleteButton.className="danger-button";
      deleteButton.type="button";
      deleteButton.textContent="Delete";
      deleteButton.setAttribute("aria-label","Delete "+record.name);
      deleteButton.addEventListener("click",()=>deleteSavedScenario(record.id,record.name));
      controls.append(deleteButton);
    }
    item.append(details,controls);
    savedList.append(item);
  }
}

function applySavedScenario(record) {
  const scenario=record.scenario;
  const displayValues={
    ...scenario,
    take_up_rate:scenario.take_up_rate*100,
    eligible_share:scenario.eligible_share*100,
    administration_rate:scenario.administration_rate*100,
    income_volatility:scenario.income_volatility*100,
  };
  for(const [name,value] of Object.entries(displayValues)) {
    const field=form.elements.namedItem(name);
    if(field) field.value=String(value);
  }
  savedForm.elements.namedItem("name").value=record.name;
  savedForm.elements.namedItem("notes").value=record.notes || "";
  selectedScenarioId=record.id;
  document.getElementById("save-scenario-button").textContent="Update selected design";
  setSavedMessage("Loaded "+record.name+". Run it again or update the saved design.","success");
  runSimulation();
  document.getElementById("scenario").scrollIntoView({behavior:"smooth",block:"start"});
}

async function persistScenario(asCopy=false) {
  const name=savedForm.elements.namedItem("name").value.trim();
  const notes=savedForm.elements.namedItem("notes").value.trim();
  const scenario=readScenario();
  const isUpdate=selectedScenarioId!==null && !asCopy;
  const path=isUpdate ? "/api/scenarios/"+selectedScenarioId : "/api/scenarios";
  const response=await apiFetch(path,{
    method:isUpdate ? "PUT" : "POST",
    headers:{"Content-Type":"application/json","Accept":"application/json"},
    body:JSON.stringify({name,notes,scenario}),
  });
  const data=await response.json();
  if(!response.ok) throw new Error(showRequestError(data,"Unable to save this scenario."));
  selectedScenarioId=data.scenario.id;
  document.getElementById("save-scenario-button").textContent="Update selected design";
  setSavedMessage(isUpdate ? "Saved design updated." : "Scenario saved to the local library.","success");
  await loadSavedScenarios();
}

async function saveScenario(event) {
  event.preventDefault();
  const button=document.getElementById("save-scenario-button");
  button.disabled=true;
  setSavedMessage("Saving scenario…");
  try {
    await persistScenario(false);
  } catch(error) {
    setSavedMessage(error instanceof Error?error.message:"Unable to save this scenario.","error");
  } finally {
    button.disabled=false;
  }
}

async function saveScenarioCopy() {
  saveCopyButton.disabled=true;
  setSavedMessage("Saving a new scenario copy…");
  const previousId=selectedScenarioId;
  selectedScenarioId=null;
  try {
    await persistScenario(true);
    if(previousId!==null) setSavedMessage("A new copy was saved. The original design was not changed.","success");
  } catch(error) {
    selectedScenarioId=previousId;
    setSavedMessage(error instanceof Error?error.message:"Unable to save this scenario copy.","error");
  } finally {
    saveCopyButton.disabled=false;
  }
}

async function deleteSavedScenario(id,name) {
  if(!window.confirm("Delete the saved scenario '"+name+"'? This cannot be undone.")) return;
  try {
    const response=await apiFetch("/api/scenarios/"+id,{method:"DELETE"});
    if(!response.ok) {
      const data=await response.json();
      throw new Error(showRequestError(data,"Unable to delete this scenario."));
    }
    if(selectedScenarioId===id) {
      selectedScenarioId=null;
      document.getElementById("save-scenario-button").textContent="Save current design";
      setSavedMessage("The selected saved scenario was deleted.");
    }
    await loadSavedScenarios();
  } catch(error) {
    setSavedMessage(error instanceof Error?error.message:"Unable to delete this scenario.","error");
  }
}

savedForm.addEventListener("submit",saveScenario);
saveCopyButton.addEventListener("click",saveScenarioCopy);
savedPreviousButton.addEventListener("click",()=>{
  if(savedPage>0) { savedPage-=1; loadSavedScenarios(); }
});
savedNextButton.addEventListener("click",()=>{
  savedPage+=1; loadSavedScenarios();
});
savedSearchInput.addEventListener("input",()=>{
  window.clearTimeout(savedSearchTimer);
  savedSearchTimer=window.setTimeout(()=>{
    savedPage=0;
    loadSavedScenarios();
  },250);
});
initializeAuth();

compareButton.addEventListener("click",runComparison);
sensitivityButton.addEventListener("click",runSensitivity);
exportButton.addEventListener("click",exportLatestResult);
