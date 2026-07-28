const state = {
  conversationId: localStorage.getItem("airlineConversationId") || null,
  runId: null,
  run: null,
};

const elements = {
  form: document.getElementById("chatForm"),
  messageInput: document.getElementById("messageInput"),
  confirmationNumber: document.getElementById("confirmationNumber"),
  messages: document.getElementById("messages"),
  sendButton: document.getElementById("sendButton"),
  examples: document.getElementById("examples"),
  runView: document.getElementById("runView"),
  emptyRun: document.getElementById("emptyRun"),
  runSummary: document.getElementById("runSummary"),
  taskList: document.getElementById("taskList"),
  approvalList: document.getElementById("approvalList"),
  toolList: document.getElementById("toolList"),
  taskCount: document.getElementById("taskCount"),
  approvalCount: document.getElementById("approvalCount"),
  toolCount: document.getElementById("toolCount"),
  refreshRun: document.getElementById("refreshRun"),
  newConversation: document.getElementById("newConversation"),
  conversationLabel: document.getElementById("conversationLabel"),
  healthBadge: document.getElementById("healthBadge"),
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function prettyJson(value) {
  return escapeHtml(JSON.stringify(value ?? {}, null, 2));
}

function appendMessage(role, content) {
  const wrapper = document.createElement("div");
  wrapper.className = `message ${role}`;
  wrapper.innerHTML = `
    <div class="avatar">${role === "user" ? "YOU" : "AI"}</div>
    <div class="bubble">${escapeHtml(content)}</div>
  `;
  elements.messages.appendChild(wrapper);
  elements.messages.scrollTop = elements.messages.scrollHeight;
}

function statusClass(status) {
  return `status-${String(status).replaceAll(" ", "_")}`;
}

function renderRun(run) {
  state.run = run;
  state.runId = run.id;
  elements.emptyRun.classList.add("hidden");
  elements.runView.classList.remove("hidden");
  elements.refreshRun.disabled = false;

  elements.runSummary.innerHTML = [
    ["Run 状态", `<span class="status-pill ${statusClass(run.status)}">${escapeHtml(run.status)}</span>`],
    ["请求类型", escapeHtml(run.request_kind)],
    ["风险等级", escapeHtml(run.risk_level)],
    ["当前 Agent", escapeHtml(run.current_agent || "-")],
    ["Run ID", escapeHtml(run.id)],
    ["会话", escapeHtml(run.conversation_id)],
    ["任务", String(run.tasks.length)],
    ["工具调用", String(run.tool_invocations.length)],
  ].map(([label, value]) => `<div class="metric"><label>${label}</label><strong>${value}</strong></div>`).join("");

  elements.taskCount.textContent = `${run.tasks.length} 项`;
  elements.taskList.innerHTML = run.tasks.map(task => `
    <article class="item-card">
      <div class="item-head">
        <div>
          <strong>${escapeHtml(task.sequence)}. ${escapeHtml(task.title)}</strong>
          <div class="item-meta">${escapeHtml(task.agent_name)} · ${escapeHtml(task.stage)}</div>
        </div>
        <span class="status-pill ${statusClass(task.status)}">${escapeHtml(task.status)}</span>
      </div>
      ${Object.keys(task.output || {}).length ? `<div class="item-body"><pre>${prettyJson(task.output)}</pre></div>` : ""}
      ${task.error_message ? `<div class="item-body">错误：${escapeHtml(task.error_message)}</div>` : ""}
    </article>
  `).join("") || `<div class="item-card">暂无任务。</div>`;

  elements.approvalCount.textContent = `${run.approvals.length} 项`;
  elements.approvalList.innerHTML = run.approvals.map(approval => {
    const pending = approval.status === "pending";
    return `
      <article class="item-card approval-card">
        <div class="item-head">
          <div>
            <strong>${escapeHtml(approval.payload.description || approval.operation_type)}</strong>
            <div class="item-meta">${escapeHtml(approval.operation_type)} · 请求方 ${escapeHtml(approval.requested_by)}</div>
          </div>
          <span class="status-pill ${statusClass(approval.status)}">${escapeHtml(approval.status)}</span>
        </div>
        <div class="item-body"><pre>${prettyJson(approval.payload)}</pre></div>
        <div class="approval-actions">
          <button class="approve" data-approval="${approval.id}" data-decision="approve" ${pending ? "" : "disabled"}>批准</button>
          <button class="reject" data-approval="${approval.id}" data-decision="reject" ${pending ? "" : "disabled"}>拒绝</button>
        </div>
      </article>
    `;
  }).join("") || `<div class="item-card">当前没有待审批操作。</div>`;

  elements.toolCount.textContent = `${run.tool_invocations.length} 次`;
  elements.toolList.innerHTML = run.tool_invocations.map(tool => `
    <article class="item-card">
      <div class="item-head">
        <div>
          <strong>${escapeHtml(tool.tool_name)}</strong>
          <div class="item-meta">${escapeHtml(tool.agent_name)} · 重试 ${tool.retry_count} 次</div>
        </div>
        <span class="status-pill ${statusClass(tool.status)}">${escapeHtml(tool.status)}</span>
      </div>
      <div class="item-body"><pre>${prettyJson({ operation_id: tool.operation_id, request: tool.request, response: tool.response })}</pre></div>
    </article>
  `).join("") || `<div class="item-card">尚未执行写工具。</div>`;
}

async function sendMessage(event) {
  event.preventDefault();
  const message = elements.messageInput.value.trim();
  if (!message) return;
  appendMessage("user", message);
  elements.messageInput.value = "";
  elements.sendButton.disabled = true;
  elements.sendButton.textContent = "正在运行…";

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        conversation_id: state.conversationId,
        confirmation_number: elements.confirmationNumber.value.trim() || null,
      }),
    });
    if (!response.ok) throw new Error(await response.text());
    const data = await response.json();
    state.conversationId = data.conversation_id;
    localStorage.setItem("airlineConversationId", state.conversationId);
    elements.conversationLabel.textContent = state.conversationId;
    appendMessage("assistant", data.response);
    renderRun(data.run);
  } catch (error) {
    appendMessage("assistant", `请求失败：${error.message}`);
  } finally {
    elements.sendButton.disabled = false;
    elements.sendButton.textContent = "发送并运行 Harness";
  }
}

async function decideApproval(approvalId, decision) {
  const reason = decision === "reject" ? prompt("请输入拒绝原因（可选）：") : null;
  const response = await fetch(`/api/approvals/${approvalId}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision, decided_by: "web-demo-user", rejection_reason: reason || null }),
  });
  if (!response.ok) throw new Error(await response.text());
  const run = await response.json();
  renderRun(run);
  if (["succeeded", "failed", "cancelled"].includes(run.status)) {
    appendMessage("assistant", run.final_response || "审批流程已结束。");
  }
}

async function refreshRun() {
  if (!state.runId) return;
  const response = await fetch(`/api/runs/${state.runId}`);
  if (response.ok) renderRun(await response.json());
}

async function loadDemoData() {
  const response = await fetch("/api/demo-data");
  const data = await response.json();
  elements.examples.innerHTML = data.examples.map((example, index) => `
    <button class="example-chip" data-example="${escapeHtml(example)}">示例 ${index + 1}</button>
  `).join("");
}

async function checkHealth() {
  try {
    const response = await fetch("/api/health");
    if (!response.ok) throw new Error();
    const data = await response.json();
    elements.healthBadge.textContent = `服务正常 · ${data.agent_mode} · ${data.domain_backend}`;
    elements.healthBadge.className = "health ok";
  } catch {
    elements.healthBadge.textContent = "服务异常";
    elements.healthBadge.className = "health error";
  }
}

elements.form.addEventListener("submit", sendMessage);
elements.refreshRun.addEventListener("click", refreshRun);
elements.approvalList.addEventListener("click", async event => {
  const button = event.target.closest("button[data-approval]");
  if (!button) return;
  button.disabled = true;
  try {
    await decideApproval(button.dataset.approval, button.dataset.decision);
  } catch (error) {
    alert(`审批失败：${error.message}`);
    button.disabled = false;
  }
});
elements.examples.addEventListener("click", event => {
  const button = event.target.closest("button[data-example]");
  if (button) elements.messageInput.value = button.dataset.example;
});
elements.newConversation.addEventListener("click", () => {
  state.conversationId = null;
  state.runId = null;
  state.run = null;
  localStorage.removeItem("airlineConversationId");
  elements.conversationLabel.textContent = "新会话";
  elements.messages.innerHTML = `<div class="message assistant"><div class="avatar">AI</div><div class="bubble">已创建新会话。</div></div>`;
  elements.runView.classList.add("hidden");
  elements.emptyRun.classList.remove("hidden");
  elements.refreshRun.disabled = true;
});

if (state.conversationId) elements.conversationLabel.textContent = state.conversationId;
loadDemoData();
checkHealth();
