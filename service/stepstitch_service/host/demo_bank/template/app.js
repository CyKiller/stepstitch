const match = /^\/accounts\/([^/]+)\/transfer$/.exec(location.pathname)
const accountId = match ? match[1] : "1001"

const form = document.getElementById("transfer-form")
const statusEl = document.getElementById("status")
document.getElementById("account").textContent = accountId

form.addEventListener("submit", async (event) => {
  event.preventDefault()
  statusEl.className = "status"
  statusEl.textContent = ""
  const response = await fetch(`/api/accounts/${accountId}/transfer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ amount: document.getElementById("amount").value }),
  })
  if (response.ok) {
    statusEl.className = "status ok"
    statusEl.textContent = "Transfer sent."
  } else {
    statusEl.className = "status err"
    statusEl.textContent = `Transfer failed (HTTP ${response.status}).`
  }
})
