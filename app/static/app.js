const state = { token: localStorage.getItem('kanban_token'), user: null, boards: [], board: null, editingCard: null };
const $ = (selector) => document.querySelector(selector);
const authView = $('#auth-view');
const appView = $('#app-view');
const deleteCardButton = $('#delete-card-button');

function escapeHtml(value = '') {
  return String(value).replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[char]));
}
function initials(value = '') {
  return String(value).trim().split(/[\s@._-]+/).filter(Boolean).slice(0, 2).map(part => part[0].toUpperCase()).join('') || 'U';
}
function showToast(message) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.classList.add('show');
  clearTimeout(showToast.timeout);
  showToast.timeout = setTimeout(() => toast.classList.remove('show'), 2600);
}
async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, { ...options, headers });
  if (response.status === 204) return null;
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || 'Не удалось выполнить запрос');
  return body;
}
function showAuthError(message, success = false) {
  const el = $('#auth-message');
  el.textContent = message;
  el.classList.toggle('success', success);
}
function switchAuth(mode) {
  const login = mode === 'login';
  $('#login-form').classList.toggle('hidden', !login);
  $('#register-form').classList.toggle('hidden', login);
  $('#show-login').classList.toggle('active', login);
  $('#show-register').classList.toggle('active', !login);
  $('#auth-heading').textContent = login ? 'Вход в систему' : 'Регистрация';
  $('#auth-intro').textContent = login
    ? 'Введите email и пароль, чтобы открыть свои доски.'
    : 'Создайте аккаунт, чтобы работать с досками и приглашать участников.';
  showAuthError('');
}
function enterApp() {
  authView.classList.add('hidden');
  appView.classList.remove('hidden');
  $('#user-name').textContent = state.user.username;
  $('#user-email').textContent = state.user.email;
  $('#user-avatar').textContent = initials(state.user.username);
}
function leaveApp() {
  localStorage.removeItem('kanban_token');
  state.token = null; state.user = null; state.board = null; state.boards = [];
  appView.classList.add('hidden'); authView.classList.remove('hidden');
  switchAuth('login');
}
async function authenticate(url, form) {
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton.disabled) return;
  const data = Object.fromEntries(new FormData(form).entries());
  submitButton.disabled = true;
  try {
    const result = await api(url, { method: 'POST', body: JSON.stringify(data) });
    state.token = result.access_token;
    state.user = result.user;
    localStorage.setItem('kanban_token', state.token);
    enterApp();
    try {
      await loadBoards();
    } catch (error) {
      showToast(error.message);
    }
  } catch (error) {
    showAuthError(error.message);
  } finally {
    submitButton.disabled = false;
  }
}
async function loadBoards(preferredId = null) {
  state.boards = await api('/api/boards');
  renderBoardList();
  if (!state.boards.length) {
    state.board = null;
    $('#board-view').classList.add('hidden');
    $('#empty-state').classList.remove('hidden');
    return;
  }
  $('#empty-state').classList.add('hidden');
  const target = state.boards.find(board => board.id === preferredId) || state.boards.find(board => board.id === state.board?.id) || state.boards[0];
  await selectBoard(target.id);
}
function renderBoardList() {
  $('#board-list').innerHTML = state.boards.map(board => `
    <button class="board-link ${state.board?.id === board.id ? 'active' : ''}" data-board-id="${board.id}" type="button">${escapeHtml(board.name)}</button>
  `).join('');
}
async function selectBoard(id) {
  state.board = await api(`/api/boards/${id}`);
  renderBoardList();
  renderBoard();
}
function renderBoard() {
  const board = state.board;
  if (!board) return;
  $('#empty-state').classList.add('hidden');
  $('#board-view').classList.remove('hidden');
  $('#board-title').textContent = board.name;
  $('#crumb-board').textContent = board.name;
  $('#board-description').textContent = board.description || '';
  const isOwner = board.owner_id === state.user.id;
  $('#rename-board').classList.toggle('hidden', !isOwner);
  $('#delete-board').classList.toggle('hidden', !isOwner);
  $('#add-member-form').classList.toggle('hidden', !isOwner);
  const people = [{...board.owner, role:'owner'}, ...board.members];
  $('#member-avatars').innerHTML = people.map(person => `<span class="member-avatar" title="${escapeHtml(person.username)}">${escapeHtml(initials(person.username))}</span>`).join('');
  $('#member-label').textContent = `${people.length} ${people.length === 1 ? 'участник' : people.length < 5 ? 'участника' : 'участников'}`;
  $('#member-management').innerHTML = isOwner ? board.members.map(person => `
    <span class="member-chip">${escapeHtml(person.username)}<button type="button" data-remove-member="${person.id}" title="Удалить участника" aria-label="Удалить ${escapeHtml(person.username)}">×</button></span>
  `).join('') : '';
  $('#columns').innerHTML = board.columns.map(column => `
    <section class="kanban-column" data-column-id="${column.id}">
      <div class="column-head">
        <div class="column-title">${escapeHtml(column.name)} <span class="column-count">${column.cards.length}</span></div>
        <div class="column-tools"><button type="button" title="Переименовать колонку" aria-label="Переименовать колонку" data-action="rename-column" data-id="${column.id}">···</button></div>
      </div>
      <div class="cards-list">${column.cards.map((card, index) => renderCard(card, column, index)).join('')}</div>
      ${column.cards.length ? '' : '<div class="column-empty">Здесь пока нет задач</div>'}
      <button class="add-card" type="button" data-action="add-card" data-column-id="${column.id}">＋ Добавить карточку</button>
    </section>
  `).join('') + `<button class="add-column" data-action="add-column" type="button">＋ Добавить колонку</button>`;
}
function renderCard(card, column, index) {
  const assignee = card.assignee;
  const due = card.due_date ? new Date(`${card.due_date}T23:59:59`) : null;
  const overdue = due && due < new Date();
  const dueLabel = card.due_date ? new Date(`${card.due_date}T00:00:00`).toLocaleDateString('ru-RU', {day:'numeric', month:'short'}) : '';
  return `<article class="task-card" data-card-id="${card.id}">
    <div class="task-title">${escapeHtml(card.title)}</div>
    ${card.description ? `<p class="task-description">${escapeHtml(card.description)}</p>` : ''}
    <div class="task-meta">
      <div class="task-assignee">${assignee ? `<span class="mini-avatar">${escapeHtml(initials(assignee.username))}</span><span>${escapeHtml(assignee.username)}</span>` : '<span>Не назначен</span>'}</div>
      ${dueLabel ? `<span class="due-date ${overdue ? 'overdue' : ''}">◷ ${escapeHtml(dueLabel)}</span>` : ''}
    </div>
    <div class="task-actions">
      <button type="button" title="Выше" aria-label="Переместить задачу выше" data-action="move-card" data-card-id="${card.id}" data-delta="-1" ${index === 0 ? 'disabled' : ''}>↑</button>
      <button type="button" title="Ниже" aria-label="Переместить задачу ниже" data-action="move-card" data-card-id="${card.id}" data-delta="1" ${index === column.cards.length - 1 ? 'disabled' : ''}>↓</button>
      <button type="button" title="Редактировать" data-action="edit-card" data-card-id="${card.id}">Изменить</button>
    </div>
  </article>`;
}
function openBoardDialog(board = null) {
  const form = $('#board-form');
  form.reset();
  $('#board-dialog-title').textContent = board ? 'Настройки доски' : 'Новая доска';
  form.elements.name.value = board?.name || '';
  form.elements.description.value = board?.description || '';
  $('#board-dialog').dataset.boardId = board?.id || '';
  const dialog = $('#board-dialog');
  if (!dialog.open) dialog.showModal();
  form.elements.name.focus();
}
function openCardDialog(card = null, columnId = null) {
  const form = $('#card-form');
  form.reset();
  state.editingCard = card;
  deleteCardButton.classList.toggle('hidden', !card);
  deleteCardButton.dataset.deleteCard = card?.id || '';
  $('#card-dialog-title').textContent = card ? 'Редактировать задачу' : 'Новая карточка';
  form.elements.card_id.value = card?.id || '';
  form.elements.title.value = card?.title || '';
  form.elements.description.value = card?.description || '';
  form.elements.due_date.value = card?.due_date || '';
  $('#card-column').innerHTML = state.board.columns.map(column => `<option value="${column.id}">${escapeHtml(column.name)}</option>`).join('');
  $('#card-column').value = card?.column_id || columnId || state.board.columns[0]?.id || '';
  const people = [{...state.board.owner}, ...state.board.members];
  $('#card-assignee').innerHTML = '<option value="">Не назначен</option>' + people.map(person => `<option value="${person.id}">${escapeHtml(person.username)} (${escapeHtml(person.email)})</option>`).join('');
  $('#card-assignee').value = card?.assignee?.id || '';
  $('#comments-section').classList.toggle('hidden', !card);
  $('#comments-list').innerHTML = '';
  if (card) loadComments(card.id);
  const dialog = $('#card-dialog');
  if (!dialog.open) dialog.showModal();
  form.elements.title.focus();
}
async function loadComments(cardId) {
  try {
    const comments = await api(`/api/cards/${cardId}/comments`);
    if (state.editingCard?.id !== cardId) return;
    $('#comments-list').innerHTML = comments.length ? comments.map(comment => `
      <div class="comment-item"><div class="comment-top"><strong>${escapeHtml(comment.user.username)}</strong><span>${new Date(comment.created_at).toLocaleString('ru-RU')}</span></div><div class="comment-text">${escapeHtml(comment.content)}</div></div>
    `).join('') : '<p class="muted" style="font-size:11px;margin:0">Пока нет комментариев.</p>';
  } catch (error) { showToast(error.message); }
}
function findCard(cardId) {
  for (const column of state.board.columns) {
    const card = column.cards.find(item => item.id === Number(cardId));
    if (card) return card;
  }
  return null;
}

function closeDialog(dialogId) {
  const dialog = document.getElementById(dialogId);
  if (dialog?.open) dialog.close();
}

function bindDialogControls() {
  document.querySelectorAll('[data-close]').forEach(button => {
    button.addEventListener('click', event => {
      event.preventDefault();
      closeDialog(button.dataset.close);
    });
  });

  document.querySelectorAll('dialog').forEach(dialog => {
    dialog.addEventListener('click', event => {
      if (event.target === dialog) dialog.close();
    });
  });

  $('#card-dialog').addEventListener('close', () => {
    state.editingCard = null;
  });
}

$('#show-login').addEventListener('click', () => switchAuth('login'));
$('#show-register').addEventListener('click', () => switchAuth('register'));
$('#login-form').addEventListener('submit', event => { event.preventDefault(); authenticate('/api/auth/login', event.currentTarget); });
$('#register-form').addEventListener('submit', event => { event.preventDefault(); authenticate('/api/auth/register', event.currentTarget); });
$('#logout').addEventListener('click', leaveApp);
$('#new-board').addEventListener('click', () => openBoardDialog());
$('#empty-create-board').addEventListener('click', () => openBoardDialog());
$('#board-list').addEventListener('click', async event => {
  const button = event.target.closest('[data-board-id]');
  if (!button) return;
  try { await selectBoard(Number(button.dataset.boardId)); } catch (error) { showToast(error.message); }
});
$('#board-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton.disabled) return;
  const data = {name: form.elements.name.value, description: form.elements.description.value};
  const boardId = $('#board-dialog').dataset.boardId;
  submitButton.disabled = true;
  try {
    const result = boardId
      ? await api(`/api/boards/${boardId}`, {method:'PATCH', body:JSON.stringify(data)})
      : await api('/api/boards', {method:'POST', body:JSON.stringify(data)});
    closeDialog('board-dialog');
    await loadBoards(result.id);
    showToast(boardId ? 'Доска обновлена' : 'Доска создана');
  } catch (error) {
    showToast(error.message);
  } finally {
    submitButton.disabled = false;
  }
});
$('#rename-board').addEventListener('click', () => openBoardDialog(state.board));
$('#delete-board').addEventListener('click', async () => {
  if (!state.board || !confirm(`Удалить доску «${state.board.name}» и все её карточки?`)) return;
  try { await api(`/api/boards/${state.board.id}`, {method:'DELETE'}); state.board = null; await loadBoards(); showToast('Доска удалена'); }
  catch (error) { showToast(error.message); }
});
$('#member-management').addEventListener('click', async event => {
  const button = event.target.closest('[data-remove-member]');
  if (!button) return;
  const userId = Number(button.dataset.removeMember);
  if (!confirm('Удалить участника с доски? Его карточки останутся, но назначение исполнителя будет сброшено.')) return;
  try { await api(`/api/boards/${state.board.id}/members/${userId}`, {method:'DELETE'}); await selectBoard(state.board.id); showToast('Участник удалён'); }
  catch (error) { showToast(error.message); }
});
$('#add-member-form').addEventListener('submit', async event => {
  event.preventDefault();
  const input = event.currentTarget.elements.email;
  try {
    await api(`/api/boards/${state.board.id}/members`, {method:'POST', body:JSON.stringify({email:input.value})});
    input.value = ''; await selectBoard(state.board.id); showToast('Участник добавлен');
  } catch (error) { showToast(error.message); }
});
$('#columns').addEventListener('click', async event => {
  const button = event.target.closest('[data-action]');
  if (!button) {
    const cardElement = event.target.closest('.task-card');
    if (cardElement) openCardDialog(findCard(cardElement.dataset.cardId));
    return;
  }
  const action = button.dataset.action;
  try {
    if (action === 'add-column') {
      const name = prompt('Название новой колонки:');
      if (name?.trim()) { await api(`/api/boards/${state.board.id}/columns`, {method:'POST', body:JSON.stringify({name})}); await selectBoard(state.board.id); }
    }
    if (action === 'rename-column') {
      const column = state.board.columns.find(item => item.id === Number(button.dataset.id));
      const name = prompt('Новое название колонки:', column?.name || '');
      if (name?.trim()) { await api(`/api/columns/${column.id}`, {method:'PATCH', body:JSON.stringify({name})}); await selectBoard(state.board.id); }
    }
    if (action === 'add-card') openCardDialog(null, Number(button.dataset.columnId));
    if (action === 'edit-card') openCardDialog(findCard(button.dataset.cardId));
    if (action === 'move-card') {
      const cardId = Number(button.dataset.cardId);
      const card = findCard(cardId);
      if (!card) return;
      const column = state.board.columns.find(item => item.id === card.column_id);
      const index = column.cards.findIndex(item => item.id === cardId);
      const next = index + Number(button.dataset.delta);
      if (next >= 0 && next < column.cards.length) {
        await api(`/api/cards/${cardId}/move`, {method:'POST', body:JSON.stringify({column_id:column.id, position:next})});
        await selectBoard(state.board.id);
      }
    }
  } catch (error) { showToast(error.message); }
});
$('#card-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton.disabled) return;
  const cardId = form.elements.card_id.value;
  const targetColumnId = Number(form.elements.column_id.value);
  const data = {
    title: form.elements.title.value,
    description: form.elements.description.value,
    assignee_id: form.elements.assignee_id.value ? Number(form.elements.assignee_id.value) : null,
    due_date: form.elements.due_date.value || null,
  };
  if (!targetColumnId) {
    showToast('Сначала создайте колонку для задачи');
    return;
  }
  submitButton.disabled = true;
  try {
    let saved;
    if (cardId) {
      saved = await api(`/api/cards/${cardId}`, {method:'PATCH', body:JSON.stringify(data)});
      if (saved.column_id !== targetColumnId) {
        const target = state.board.columns.find(item => item.id === targetColumnId);
        if (!target) throw new Error('Выбранная колонка больше не существует');
        await api(`/api/cards/${cardId}/move`, {method:'POST', body:JSON.stringify({column_id:targetColumnId, position:target.cards.length})});
      }
    } else {
      await api(`/api/columns/${targetColumnId}/cards`, {method:'POST', body:JSON.stringify(data)});
    }
    closeDialog('card-dialog');
    await selectBoard(state.board.id);
    showToast(cardId ? 'Карточка обновлена' : 'Карточка создана');
  } catch (error) {
    showToast(error.message);
  } finally {
    submitButton.disabled = false;
  }
});
$('#comment-form').addEventListener('submit', async event => {
  event.preventDefault();
  const cardId = state.editingCard?.id;
  const form = event.currentTarget;
  const input = form.elements.content;
  const submitButton = form.querySelector('button[type="submit"]');
  if (!cardId || submitButton.disabled) return;
  submitButton.disabled = true;
  try {
    await api(`/api/cards/${cardId}/comments`, {method:'POST', body:JSON.stringify({content:input.value})});
    input.value = '';
    await loadComments(cardId);
  } catch (error) {
    showToast(error.message);
  } finally {
    submitButton.disabled = false;
  }
});
bindDialogControls();

deleteCardButton.addEventListener('click', async () => {
  const cardId = Number(deleteCardButton.dataset.deleteCard);
  if (!cardId || !confirm('Удалить эту карточку?')) return;
  deleteCardButton.disabled = true;
  try {
    await api(`/api/cards/${cardId}`, {method:'DELETE'});
    closeDialog('card-dialog');
    await selectBoard(state.board.id);
    showToast('Карточка удалена');
  } catch (error) {
    showToast(error.message);
  } finally {
    deleteCardButton.disabled = false;
  }
});

async function boot() {
  if (!state.token) return;
  try {
    state.user = await api('/api/me');
    enterApp();
    await loadBoards();
  } catch (_error) { leaveApp(); }
}
boot();
