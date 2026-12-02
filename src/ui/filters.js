// Filtro de pedidos: envia inicio/fim para GET /pedidos.
document.getElementById("filtro").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = new URLSearchParams(new FormData(e.target)).toString();
  const r = await fetch("/pedidos?" + q);
  const erro = document.getElementById("erro");
  const lista = document.getElementById("lista");
  if (!r.ok) {
    let msg = "";
    try { msg = (await r.json()).erro || ""; } catch (_) { /* corpo nao-JSON */ }
    erro.textContent = msg ? "Filtro invalido: " + msg : "Filtro invalido";
    lista.replaceChildren();
    return;
  }
  erro.textContent = "";
  const { pedidos } = await r.json();
  lista.replaceChildren();
  for (const p of pedidos) {
    const li = document.createElement("li");
    li.textContent = `#${p.id} ${p.cliente} - ${p.criado_em}`;
    lista.appendChild(li);
  }
});
