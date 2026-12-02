// Filtro de pedidos: envia inicio/fim para GET /pedidos.
document.getElementById("filtro").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = new URLSearchParams(new FormData(e.target)).toString();
  const r = await fetch("/pedidos?" + q);
  const erro = document.getElementById("erro");
  const lista = document.getElementById("lista");
  if (!r.ok) { erro.textContent = "Filtro invalido"; lista.innerHTML = ""; return; }
  erro.textContent = "";
  const { pedidos } = await r.json();
  lista.innerHTML = pedidos.map(p => `<li>#${p.id} ${p.cliente} - ${p.criado_em}</li>`).join("");
});
