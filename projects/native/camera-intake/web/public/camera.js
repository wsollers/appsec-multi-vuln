const $ = id => document.getElementById(id);
const origin = "http://127.0.0.1:8784", issuer = origin + "/oidc";
const client = "camera-web", redirect = origin + "/callback";
const b64 = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes)))
  .replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
const decode = s => Uint8Array.from(atob(s.replaceAll("-", "+").replaceAll("_", "/")), c => c.charCodeAt(0));
const text = new TextEncoder();
const random = () => b64(crypto.getRandomValues(new Uint8Array(32)));
let token;

function action(f) {
  return async event => {
    event?.preventDefault();
    try { $("message").textContent = ""; await f(); }
    catch (e) { $("message").textContent = e.message; }
  };
}
async function checked(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) throw new Error(`Request failed (${res.status})`);
  return res;
}
$("login").onclick = action(async () => {
  const state = random(), nonce = random(), verifier = random();
  sessionStorage.setItem("pending", JSON.stringify({state, nonce, verifier}));
  const challenge = b64(await crypto.subtle.digest("SHA-256", text.encode(verifier)));
  location.assign(issuer + "/authorize?" + new URLSearchParams({
    client_id: client, redirect_uri: redirect, scope: "openid photos", response_type: "code",
    state, nonce, code_challenge_method: "S256", code_challenge: challenge
  }));
});
async function callback() {
  const q = new URLSearchParams(location.search);
  history.replaceState(null, "", "/");
  const p = JSON.parse(sessionStorage.getItem("pending"));
  sessionStorage.removeItem("pending");
  if (!p || q.get("state") !== p.state || !q.get("code")) throw new Error("Unmatched sign-in response");
  const result = await (await checked(issuer + "/token", {method:"POST", body:new URLSearchParams({
    grant_type:"authorization_code", client_id:client, redirect_uri:redirect,
    code:q.get("code"), code_verifier:p.verifier
  })})).json();
  const parts = result.id_token.split(".");
  if (parts.length !== 3) throw new Error("Invalid ID token");
  const object = s => JSON.parse(new TextDecoder().decode(decode(s)));
  const header = object(parts[0]);
  const jwks = await (await checked(issuer + "/keys")).json();
  const jwk = jwks.keys.find(k => k.kid === header.kid && k.alg === "RS256" && k.use === "sig");
  if (!jwk || header.alg !== "RS256") throw new Error("Unknown identity key");
  const key = await crypto.subtle.importKey("jwk", jwk, {name:"RSASSA-PKCS1-v1_5", hash:"SHA-256"}, false, ["verify"]);
  const valid = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, decode(parts[2]), text.encode(parts.slice(0,2).join(".")));
  const id = object(parts[1]), now = Date.now()/1000;
  if (!valid || id.iss !== issuer || id.aud !== client || id.nonce !== p.nonce ||
      !Number.isInteger(id.exp) || id.exp <= now || !Number.isInteger(id.iat) || id.iat > now + 30 ||
      !["alice","bob"].includes(id.sub)) throw new Error("Invalid sign-in claims");
  token = result.access_token;
  $("account").textContent = id.sub;
  $("upload").hidden = false;
  await refresh();
}
function api(path, method = "GET", headers = {}, body) {
  return checked("/api/photos" + path, {method, headers:{...headers, Authorization:"Bearer " + token}, body});
}
async function refresh() {
  $("roll").replaceChildren();
  for (const p of await (await api("")).json()) {
    const row = document.createElement("li"), download = document.createElement("button"), del = document.createElement("button");
    row.append(p.id + (p.gps ? ` (${p.gps.join(", ")}) ` : " "), download, del);
    download.textContent = "Download";
    download.onclick = action(async () => {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await (await api(`/${p.id}/content`)).blob());
      link.download = p.id + ".jpg"; link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
    del.textContent = "Delete";
    del.onclick = action(async () => { await api("/" + p.id, "DELETE"); await refresh(); });
    $("roll").append(row);
  }
}
$("upload").onsubmit = action(async () => {
  const headers = {"Content-Type":"image/jpeg"};
  if ($("lat").value || $("lon").value) {
    headers["X-Latitude"] = $("lat").value; headers["X-Longitude"] = $("lon").value;
  }
  await api("", "POST", headers, $("file").files[0]); await refresh();
});
if (location.pathname === "/callback") action(callback)();
