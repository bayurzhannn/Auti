import render from "./view.js"

const platform = document.querySelector("#platform")
const panel = document.querySelector("#panel")
panel.addEventListener("close",()=>{ if(!panel.open)panel.replaceChildren() })
const channel = "BroadcastChannel" in window ? new BroadcastChannel("neurostep") : null
const mark = '<div class="logo"><img src="/app/static/mark.svg" width="34" height="34" alt="">Neuro<span>Step</span></div>'
const arrow = '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="M3 12h17m-7-7 7 7-7 7"/></svg>'
const failure = '<div role="alert" class="problem" hidden></div>'
let session, active, lifetime = 0, invite = false, trial = false
const password = (name, title, fresh=false) =>
    `<label>${title}<span class="secret">
       <input name="${name}" required autocomplete="${fresh?"new":"current"}-password" type="password" maxlength="128" ${fresh?'minlength="12" placeholder="От 12 символов"':""}>
       <button class="quiet" type="button" data-eye aria-label="Показать пароль" aria-pressed="false">
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12Q12 -3 22 12Q12 27 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0"/><path class="slash" d="M4 4L20 20"/></svg>
       </button></span></label>`

function clear(){
    ++lifetime
    panel.close()
    panel.replaceChildren()
    const main = platform.querySelector("main")
    clearTimeout(main.timer)
    clearTimeout(main.saveTimer)
    clearTimeout(main.speechTimer)
    main.audio?.pause()
    window.speechSynthesis?.cancel()
    const next = document.createElement("main")
    next.lang = "ru"
    main.replaceWith(next)
    active = null
    session = null
    return next
}

async function api(route, data={}){
    const response = await fetch("/api/"+route, {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({...data, session}), credentials:"same-origin", cache:"no-store",
        keepalive:route==="autosave",signal:AbortSignal.timeout(90000)
    })
    const body = await response.json()
    if(!response.ok) throw Object.assign(new Error(body.error), {status:response.status, body})
    return body
}

function message(error){
    return error.status ? error.message : "Не удалось связаться с NeuroStep. Проверьте соединение и повторите попытку."
}

function showIssue(box, text){
    const alert = box.querySelector(".problem")
    alert.textContent = text
    alert.hidden = false
}

function welcome(register=false, note=""){
    const main = clear()
    main.className = "welcome"
    document.title = "NeuroStep · " + (register ? "Регистрация" : "Вход")
    main.innerHTML = `
      <section class="cover">
        ${mark}
        <div class="intro">Повседневные дела<br><em>шаг за шагом</em></div>
        <div class="still"><img alt="" width="960" height="640" fetchpriority="high" src="/art/desk-960.webp"
           srcset="/art/desk-480.webp 480w, /art/desk-960.webp 960w" sizes="(max-width:768px) 45vw, 460px">
          <svg class="trail" viewBox="0 0 245 176" aria-hidden="true">
            <path d="M-4 8C120 11 101 153 58 108S139 30 196 137" fill="none" stroke="#206453" stroke-width="3" stroke-dasharray="6 9" stroke-linecap="round"/>
            <path fill="#f3b446" stroke="#fff5d8" stroke-width="4" d="M203 107q6-11 12 1l5 12 16 2q10 3 2 11l-11 10 2 16q0 9-9 5l-13-7-15 6q-9 3-7-8l3-14-11-11q-6-8 4-10l15-1Z"/>
          </svg>
        </div>
      </section>
      <section class="access">
        <form id="signin" method="post">
          ${trial?'<div class="trial" role="note"><b>Тестовая версия.</b> Аккаунты и квесты могут удалиться в любой момент. Не указывайте настоящие имена и пароли от других сайтов. Фото не проверяются антивирусом, поэтому снимайте только предметы и комнату.</div>':""}
          <div class="kicker">Семейный кабинет</div>
          <h1>${register?"Создайте аккаунт":"Вход для родителей"}</h1>
          <p>${register?"Один аккаунт для семьи. Пожалуйста, не указывайте имя ребёнка.":"Здесь хранятся ваши квесты, план дня и история занятий."}</p>
          <label>Логин<input name="login" required autocomplete="username" autocapitalize="none" spellcheck="false"
            minlength="3" maxlength="32" placeholder="${register?"Например, solnyshko":"Ваш логин"}"></label>
          ${password("password","Пароль",register)}
          ${register && invite?'<label>Код приглашения<input name="code" required autocomplete="off" maxlength="64"></label>':""}
          ${register?`<label class="consentLine"><input name="adult" type="checkbox" required>
            <span>Я взрослый. Принимаю условия использования и согласен на обработку данных семьи по политике приватности.</span></label>`:""}
          ${failure}
          <button class="primary fill" type="submit">${register?"Создать аккаунт":"Войти"} ${arrow}</button>
          <div class="switcher">${register?"Уже есть аккаунт?":"Впервые здесь?"}
            <button type="button" class="link" id="switch">${register?"Войти":"Создать аккаунт"}</button>
          </div>
          <details><summary>${register?"Что сохраняется в кабинете?":"Забыли пароль?"}</summary>
             <p>${register?"Логин, настройки, квесты, фото и история занятий. На этом сервере доступ к файлам также есть у администратора. Проверяйте снимки перед показом ребёнку.":"Попросите организатора пилота сбросить пароль для вашего логина. Передавать старый пароль не нужно."}</p>
          </details>
          <footer><a href="/privacy#privacy" target="_blank" rel="noopener">Приватность</a> · <a href="/terms#terms" target="_blank" rel="noopener">Условия</a></footer>
        </form>
      </section>`
    const form = main.querySelector("form")
    if(note) showIssue(form,note)
    form.querySelector("#switch").onclick = ()=>welcome(!register)
    form.onsubmit = e=>{
        e.preventDefault()
        submit(form, register?"register":"login", async ()=>{
            channel?.postMessage("changed")
            await boot()
        })
    }
}

async function submit(form, route, done){
    const submitter = form.querySelector("[type=submit]")
    if(submitter.disabled) return
    submitter.disabled = true
    const version = lifetime
    const data = Object.fromEntries(new FormData(form))
    if(data.adult) data.adult = true
    if(route==="privacy"){
        data.local=!!data.local
        data.blur=!!data.blur
    }
    try {
        const body = await api(route,data)
        if(version === lifetime) await done(body)
    } catch(error){
        if(version !== lifetime)return
        if(error.status === 401 || error.status === 409) return boot()
        if(error.body?.challenge){
            form.querySelector(".challenge")?.remove()
            const block=document.createElement("label")
            block.className="challenge"
            block.innerHTML='<img alt="Проверка входа"><input name="challenge" type="hidden">Цифры на картинке<input name="answer" required inputmode="numeric">'
            block.querySelector("img").src="data:image/png;base64,"+error.body.image
            block.querySelector("[name=challenge]").value=error.body.challenge
            submitter.before(block)
        }
        showIssue(form, message(error))
    } finally {
        submitter.disabled = false
    }
}

function modal(title, html, dismiss=true){
    panel.innerHTML = `<div class="line"><h2 id="panelTitle">${title}</h2>
      ${dismiss?'<button type="button" class="quiet" data-close aria-label="Закрыть">×</button>':""}</div>${html}`
    panel.oncancel = dismiss ? null : event=>event.preventDefault()
    if(!panel.open)panel.showModal()
    panel.querySelector("[data-close]")?.addEventListener("click",()=>panel.close())
}

// Keep the browser's own banner away from a child. The adult installs from the account panel.
let installer
addEventListener("beforeinstallprompt",event=>{ event.preventDefault(); installer=event })
addEventListener("appinstalled",()=>{
    installer=null
    if(panel.querySelector("#install"))panel.close()
})
const installed=()=>matchMedia("(display-mode: standalone)").matches || navigator.standalone===true

function install(){
    const agent=navigator.userAgent
    const apple=/iPhone|iPad|iPod/.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints>1)
    const local=["localhost","127.0.0.1"].includes(location.hostname)
    const steps=apple?["Откройте эту страницу в Safari.","Нажмите «Поделиться».","Выберите «На экран „Домой“» и подтвердите."]:
        ["Откройте эту страницу в Chrome.","Нажмите меню ⋮ справа вверху.","Выберите «Установить приложение» или «Добавить на главный экран»."]
    modal("Установить NeuroStep",`<div id="install">
        <p>На экране появится значок. NeuroStep будет открываться в отдельном окне, без адресной строки.</p>
        ${installer?'<button type="button" class="primary fill" id="installNow">Установить</button>':
            `<ol>${steps.map(step=>`<li>${step}</li>`).join("")}</ol>`}
        ${local?"<p>Сейчас NeuroStep работает только на этом компьютере. На телефон его можно установить после размещения на сайте с HTTPS.</p>":""}
        <p>Для занятий нужен интернет. Чтобы заниматься без него, скачайте плеер в редакторе квеста.</p></div>`)
    const button=panel.querySelector("#installNow")
    if(button)button.onclick=async()=>{
        const prompt=installer
        installer=null
        button.disabled=true
        await prompt.prompt()
        panel.close()
    }
}

function profile(){
    modal("Мой аккаунт", `<p id="identity"></p>
      ${active.organizer?'<button type="button" class="fill primary" data-account="report">Кабинет организатора</button>':""}
      <button type="button" class="fill" data-account="membership">Подписка и оплата</button>
      ${installed()?"":'<button type="button" class="fill" data-account="install">Установить приложение</button>'}
      <button type="button" class="fill" data-account="feedback">Оставить отзыв о пилоте</button>
      <button type="button" class="fill" data-account="privacy">PIN и защита фото</button>
      <button type="button" class="fill" data-account="password">Сменить пароль</button>
      <button type="button" class="fill" data-account="ticket">Проверка файлов по тикету</button>
      ${active.organizer?'<button type="button" class="fill" data-account="support-check">Проверить тикет</button>':""}
      <button type="button" class="fill quiet" data-account="erase">Удалить аккаунт</button>
      <button type="button" class="fill quiet" data-account="logout">Выйти из аккаунта</button>`)
    panel.querySelector("#identity").textContent = active.login
}

async function report(){
    modal("Пилот",'<p role="status">Собираем отчёт…</p>')
    const version = lifetime
    try{
        const data = await api("report")
        if(version!==lifetime || !panel.open)return
        modal("Пилот", `
            <p>За последние 7 дней, включая сегодня. Аккаунты организаторов исключены из статистики.</p>
            <dl class="metrics">
                <div><dt>Всего семей</dt><dd>${data.total}</dd></div>
                <div><dt>Семей с завершённым квестом</dt><dd>${data.active}</dd></div>
                <div><dt>Завершено квестов</dt><dd>${data.completed}</dd></div>
            </dl>
            ${data.invitation?'<button type="button" class="primary fill" id="invite">Получить код приглашения</button><div role="status" id="code"></div>':""}
            ${data.budget?.count?`<h3>Расходы за сегодня</h3><p>По тарифам сервисов ≈ $${data.budget.total}. Серий с расходами — ${data.budget.count}. Самая дорогая серия ≈ $${data.budget.largest}.</p>`:""}
            ${data.services?.length?`<h3>Сервисы за 7 дней</h3>${data.services.map(s=>`<p>${s.stage} · ${s.calls} вызовов · ${s.ms} мс в среднем · ${s.errors} ошибок · ${s.retries} повторов · ≈ $${s.cost}</p>`).join("")}`:""}
            <h3>Последние отзывы</h3>
            <div id="responses"></div>`)
        const notes = panel.querySelector("#responses")
        if(!data.notes.length)notes.textContent="Здесь появятся сообщения от участников."
        const labels={issue:"Трудность",idea:"Идея",success:"Что помогло"}
        for(const item of data.notes){
            const title=document.createElement("strong")
            title.textContent=labels[item.topic]+" · "+item.day
            const comment=document.createElement("p")
            comment.textContent=item.comment
            notes.append(title,comment)
        }
        const inviteButton=panel.querySelector("#invite")
        if(inviteButton)inviteButton.onclick=async()=>{
            inviteButton.disabled=true
            const code=panel.querySelector("#code")
            try{
                const result=await api("invite")
                code.textContent="Одно приглашение на 7 дней. Передайте код лично взрослому."
                const field=document.createElement("input")
                field.readOnly=true
                field.value=result.code
                field.setAttribute("aria-label","Код приглашения")
                code.append(field)
                field.select()
            }catch(error){code.textContent=message(error)}
            finally{inviteButton.disabled=false}
        }
    }catch(error){
        if(version===lifetime && panel.open)modal("Отчёт недоступен","<p>Проверьте соединение и права организатора.</p>")
    }
}

const tenge=value=>value.toLocaleString("ru-RU",{maximumFractionDigits:2})+" ₸"
const when=seconds=>new Date(seconds*1000).toLocaleString("ru-RU",{day:"numeric",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit"})

function forecast(price){
    modal("Расчёт за месяц",`<p>Пример для планирования. Сведения о семьях и платежах здесь не используются.</p>
        <form id="forecast">
            <div class="numbers">
            <label>Подписок<input type="number" name="count" min="0" max="1000000" value="100" required></label>
            <label>Цена, ₸<input type="number" name="price" min="1" max="1000000" value="${price}" required></label>
            <label>Комиссия, %<input type="number" name="rate" min="0" max="100" step="0.01" value="2.5" required></label>
            <label>ИИ и сервер, ₸<input type="number" name="cost" min="0" max="1000000000" value="0" required></label>
            </div>
            <div role="status" id="estimate"></div>
            <p>Ставка для примера. Уточните её у провайдера. Расходы укажите за весь месяц. Налоги и возвраты не учтены.</p>
        </form><button class="fill" type="button" data-account="membership">К подписке</button>`)
    const form=panel.querySelector("#forecast")
    form.onsubmit=event=>event.preventDefault()
    form.oninput=()=>{
        const output=panel.querySelector("#estimate")
        if(!form.checkValidity()){
            output.textContent="Проверьте значения в полях."
            return
        }
        const {count,price,rate,cost}=Object.fromEntries(new FormData(form))
        const gross=Number(count)*Number(price)
        const fee=Math.round(gross*Number(rate))/100
        output.innerHTML=`<dl class="metrics"><div><dt>Выручка</dt><dd>${tenge(gross)}</dd></div>
            <div><dt>Комиссия</dt><dd>${tenge(fee)}</dd></div>
            <div><dt>После расходов</dt><dd>${tenge(gross-fee-Number(cost))}</dd></div></dl>`
    }
    form.oninput()
}

async function membership(){
    const version=lifetime
    modal("Подписка",`<div class="membership"><p role="status">Проверяем доступ…</p>${failure}</div>`)
    const box=panel.querySelector(".membership")
    const current=()=>version===lifetime && box.isConnected && panel.open
    async function update(op,data={}){
        if(box.getAttribute("aria-busy")==="true")return
        box.setAttribute("aria-busy","true")
        try{
            const state=await api(op,data)
            if(!current())return
            draw(state)
            if(active.screen==="home" && active.tab==="day"){
                active.planLimit=state.active?state.capacity:1
                show({signedIn:true,session,view:active})
            }
        }catch(error){
            if(!current())return
            if(error.status===401 || error.status===409)return boot()
            if(op==="membership")box.innerHTML=failure+'<button type="button" class="fill" data-account="membership">Проверить снова</button>'
            showIssue(box,message(error))
        }finally{
            box.setAttribute("aria-busy","false")
        }
    }
    function drawPaddle(state){
        const {order,prices,until,history}=state
        const demo=state.mode==="paddle_demo"
        const pending=order?.status==="pending"
        const dollars=cents=>new Intl.NumberFormat("ru-RU",{style:"currency",currency:"USD"}).format(cents/100)
        const labels={month:"месяц",year:"год"}
        const cost=plan=>dollars(prices[plan])+" в "+labels[plan]
        const plan=order?.plan||"month"
        const choose=!order||(pending&&!demo&&!order.url)
        let actions=""
        if(choose){
            actions=`<form method="post">
                ${pending?`<p>Счёт на ${cost(plan)} ещё не готов. Повторите запрос.</p>`:
                `<fieldset class="usdPlans"><legend>Срок подписки</legend>
                ${["month","year"].map(id=>`<label><input type="radio" name="plan" value="${id}" ${id===plan?"checked":""}>
                    <span>${id==="month"?"На месяц":"На год"}<strong>${dollars(prices[id])}</strong></span></label>`).join("")}</fieldset>`}
                ${password("password","Пароль взрослого")}
                <label class="toggle"><input type="checkbox" name="renew" required>
                <span>Согласен на тестовое продление за <b data-price>${cost(plan)}</b></span></label>
                <button class="fill primary" type="submit">${pending?"Повторить запрос":demo?"Попробовать в демо":"Создать счёт в Paddle Sandbox"}</button>
            </form>`
        }else if(pending){
            actions=`<p role="status">Тестовая подписка с продлением · ${cost(plan)}</p>
              ${demo?'<button type="button" class="fill primary" data-pay="demo-payment">Подтвердить в демо</button>':
              '<a class="bankLink" target="_blank" rel="noopener noreferrer">Открыть Paddle Sandbox ↗</a><p>Введите тестовые данные Paddle. Вернитесь сюда и нажмите «Проверить статус».</p>'}`
        }else{
            actions=`<p role="status">${until?"Доступ до "+when(until)+".":"Нет действующего оплаченного периода."}
              ${order.renew?(demo?"Продление показано для примера.":"Продление в Sandbox · "+cost(order.plan)+"."):"Продление выключено."}</p>
              ${until?'<button type="button" class="fill primary" data-plans>Перейти в «Мой день»</button>':""}`
        }
        box.innerHTML=`<div class="testLabel">${demo?"Демо в долларах · без карты и списаний":"Paddle Sandbox · только тестовая карта"}</div>
            <div class="planCard"><div><h3>Семья</h3><b>${order?cost(order.plan):"до "+state.capacity+" распорядков"}</b></div>
            <p>Квесты, фотографии и один распорядок остаются бесплатными.</p></div>
            ${failure}${actions}
            ${!demo&&order?'<button type="button" class="fill" data-pay="payment-status">Проверить статус</button>':""}
            ${order?.renew?`<button type="button" class="fill quiet" data-pay="cancel-invoice">${pending?"Отменить счёт":"Отключить продление"}</button>`:""}
            ${state.active&&demo?`<details class="endDemo"><summary>Завершить демо</summary>
              <p>Имитируем полный возврат. Все распорядки останутся у вас.</p>
              <button type="button" class="fill" data-pay="demo-refund">Вернуться на бесплатный тариф</button></details>`:""}
            ${history.length?`<details><summary>Тестовые операции</summary>${history.map(item=>`<div class="entry"><span>${when(item.paid_at)}</span>
              <strong>${dollars(item.amount)}</strong>${item.returned?`<span>Возврат · ${dollars(item.returned)}</span>`:""}</div>`).join("")}</details>`:""}
            ${demo&&!order?'<button class="fill" type="button" data-tenge>Вернуться к тарифу в тенге</button>':""}
            <button type="button" class="fill quiet" data-account="profile">Мой аккаунт</button>`
        panel.scrollTop=0
        const link=box.querySelector(".bankLink")
        if(link)link.href=order.url
        const form=box.querySelector("form")
        if(form){
            form.onchange=event=>{
                if(event.target.name!=="plan")return
                form.querySelector("[data-price]").textContent=cost(event.target.value)
                form.elements.renew.checked=false
            }
            form.onsubmit=event=>{
                event.preventDefault()
                const selected=form.elements.plan?.value||plan
                const input=form.elements.password
                const data={provider:"paddle",plan:selected,amount:prices[selected],renew:form.elements.renew.checked,password:input.value}
                input.value=""
                return update("checkout",data)
            }
        }
        box.onclick=event=>{
            const button=event.target.closest("button")
            if(!button||box.getAttribute("aria-busy")==="true")return
            if(button.hasAttribute("data-tenge"))return update("membership")
            if(button.hasAttribute("data-plans")){
                panel.close()
                return platform.querySelector('[data-tab="day"]')?.click()
            }
            if(button.dataset.pay)return update(button.dataset.pay,{provider:"paddle",order:order.id})
        }
    }
    function draw(state){
        if(state.currency==="USD")return drawPaddle(state)
        const {order,mode,capacity,until,history}=state
        const demo=mode==="demo"
        const pending=order?.status==="pending"
        const price=tenge(order?.amount??state.amount)
        const stop=pending?"Отменить счёт":"Отключить продление"
        let actions=""
        if(mode==="off"){
            actions="<p>Оформление пока закрыто. Бесплатный доступ остаётся у вас.</p>"
        }else if(pending && (demo || order.url)){
            actions=`<p role="status">Счёт на ${price} · ${order.renew?"с ежемесячным продлением":"без продления"}</p>
            ${demo?'<button type="button" class="primary fill" data-pay="demo-payment">Подтвердить в демо</button>':
            '<a class="bankLink" target="_blank" rel="noopener noreferrer">Открыть тестовую страницу TipTop Pay ↗</a><p>Используйте только тестовую карту. Затем вернитесь сюда и проверьте статус.</p>'}`
        }else if((!order && !state.active) || pending){
            actions=`<form method="post">
                ${pending?"<p>Ссылка ещё не получена. Запросите её снова для этого же счёта.</p>":""}
                ${password("password","Пароль взрослого")}
                <label class="toggle"><input type="checkbox" name="renew" ${order?.renew?"checked":""} ${pending?"disabled":""}>
                  ${demo?"Показать, как работает отмена продления":"Согласен на тестовое продление каждый месяц за "+price}</label>
                <button class="primary fill" type="submit">${pending?"Повторить запрос":demo?"Попробовать в демо":"Создать тестовый счёт"}</button>
            </form>`
        }else if(state.active){
            actions=`<p role="status">Доступ до ${when(until)}. ${order?.renew?(demo?"Продление показано для примера.":"Включено ежемесячное тестовое продление."):"Продление выключено."}</p>
                <button class="primary fill" type="button" data-plans>Перейти в «Мой день»</button>`
        }else if(order?.renew){
            actions="<p>Оплаченного периода нет. Проверьте статус или отключите продление.</p>"
        }
        box.innerHTML=`
            ${mode==="off"?"":`<div class="testLabel">${demo?"Демо · без карты и списаний":"Тестовый терминал · только учебные платежи"}</div>`}
            <div class="planCard"><div><h3>Семья</h3><b>${state.active?"Активна":price+" / месяц"}</b></div>
                <p>Сохраняйте до ${capacity} распорядков. Утром можно выбрать «Будний день» или «Выходной».</p>
            </div>
            <p>Бесплатно доступны один распорядок, все квесты, свои фото и занятия. После окончания подписки сохранённые планы можно открывать и менять.</p>
            ${failure}${actions}
            ${order?`<button type="button" class="fill" data-pay="membership">Проверить статус</button>
                       <button type="button" class="quiet fill" data-pay="cancel-invoice">${stop}</button>`:""}
            ${demo&&state.demoId?`<details class="endDemo"><summary>Завершить демо</summary>
                <p>Имитируем полный возврат. Ваши распорядки сохранятся, а демо можно будет запустить заново.</p>
                <button class="fill" type="button" data-end-demo>Вернуться на бесплатный тариф</button></details>`:""}
            ${history.length?`<details><summary>Тестовые операции</summary>${history.map(row=>`<div class="entry">
              <span>${when(row.paid_at)}</span><strong>${tenge(row.amount)}</strong>
              ${row.returned?`<span>Возврат · ${tenge(row.returned/100)}</span>`:""}</div>`).join("")}</details>`:""}
            ${demo&&!order&&!state.active?'<button type="button" class="fill" data-dollar>Тарифы Paddle в долларах</button>':""}
            ${active.organizer?'<button type="button" class="fill" data-forecast>Рассчитать выручку</button>':""}
            <button type="button" class="fill quiet" data-account="profile">Мой аккаунт</button>`
        panel.scrollTop=0
        const bankLink=box.querySelector(".bankLink")
        if(bankLink)bankLink.href=order.url
        const form=box.querySelector("form")
        if(form)form.onsubmit=event=>{
            event.preventDefault()
            const input=form.elements.password
            const data={password:input.value,amount:state.amount,renew:form.elements.renew.checked}
            input.value=""
            return update("checkout",data)
        }
        box.onclick=event=>{
            const button=event.target.closest("button")
            if(!button || box.getAttribute("aria-busy")==="true")return
            if(button.hasAttribute("data-dollar"))return update("membership",{provider:"paddle"})
            if(button.hasAttribute("data-forecast"))return forecast(state.amount)
            if(button.hasAttribute("data-plans")){
                panel.close()
                return platform.querySelector('[data-tab="day"]')?.click()
            }
            if(button.hasAttribute("data-end-demo"))return update("demo-refund",{order:state.demoId})
            if(button.dataset.pay)return update(button.dataset.pay,{order:order.id})
        }
    }
    await update("membership")
}

function account(action){
    if(action==="membership" && active?.screen==="home")return membership()
    if(action==="profile")return profile()
    if(action==="report")return report()
    if(action==="install")return install()
    const [title,html,button] = {
        logout:["Выйти из аккаунта?", "<p>Сохранённые квесты останутся в кабинете.</p>", "Выйти"],
        ticket:["Разрешить проверку?",'<p>Организатор сможет один раз проверить целостность файлов в течение часа. Он увидит только количество проверенных файлов и ошибок. Передайте код лично.</p>'+password("password","Пароль"),"Создать тикет"],
        "support-check":["Проверка файлов",'<label>Код тикета<input name="ticket" required></label>',"Проверить"],
        erase:["Удалить аккаунт?",'<p>Квесты, фотографии, история и отзывы будут удалены без возможности восстановления. Плановые резервные копии хранятся до 28 дней.</p><label>Впишите свой логин<input name="confirm" required></label>'+password("password","Пароль"),"Удалить безвозвратно"],
        privacy:["PIN и защита фото",password("password","Пароль взрослого")+`
          <label>Новый PIN для выхода из занятия<input name="pin" type="password" inputmode="numeric" pattern="[0-9]{6}" placeholder="6 цифр. Можно оставить пустым" autocomplete="off"></label>
          <label class="toggle"><input type="checkbox" name="local" ${active.local?"checked":""}>Обрабатывать фото только на сервере NeuroStep</label>
          <label class="toggle"><input type="checkbox" name="blur" ${active.blur?"checked":""}>Скрывать обнаруженные лица размытием на снимках</label>
          <p>Если лицо останется видимым, снимок будет отклонён.</p>`, "Сохранить"],
        unlock:["Родителю",active.pin?'<label>Введите PIN взрослого<input name="password" type="password" required inputmode="numeric" maxlength="6" autocomplete="off"></label>': '<p>Чтобы вернуться в кабинет, введите пароль взрослого.</p>'+password("password","Пароль"), "Вернуться"],
        password:["Сменить пароль", "<p>После смены пароля понадобится заново войти на всех устройствах.</p>"+
                  password("password","Текущий пароль")+password("replacement","Новый пароль",true), "Сохранить пароль"],
        feedback:["Отзыв о пилоте", `<p>Отзыв получит организатор пилота. Не указывайте имена детей и другие личные данные.</p>
           <label>Тема<select name="topic"><option value="issue">Возникла трудность</option>
            <option value="idea">Есть предложение</option><option value="success">Что помогло</option></select></label>
           <label>Сообщение<textarea name="comment" required maxlength="1000" rows="4"></textarea></label>`, "Отправить отзыв"]
    }[action]
    modal(title,`<form method="post">${html}${failure}<button type="submit" class="primary fill">${button}</button></form>`)
    const form = panel.querySelector("form")
    form.querySelector("input")?.focus()
    form.onsubmit = event=>{
        event.preventDefault()
        submit(form,action,body=>{
            if(action==="feedback")return modal("Спасибо за отзыв",'<p>Сообщение сохранено для организатора пилота.</p>')
            if(action==="ticket"){
                modal("Код тикета",'<input readonly aria-label="Код тикета">')
                panel.querySelector("input").value=body.code
                return
            }
            if(action==="support-check")return modal("Проверка завершена",`<p>Проверено файлов — ${body.files}. Ошибок — ${body.damaged}.</p>`)
            if(action==="privacy")return boot()
            if(action==="unlock"){
                panel.close()
                panel.replaceChildren()
                if(document.fullscreenElement)document.exitFullscreen().catch(()=>{})
                channel?.postMessage("changed")
                return show(body)
            }
            channel?.postMessage("changed")
            invite = body.invitation; trial = body.trial
            welcome(false,action==="password"?"Пароль изменён. Войдите заново.":"")
        })
    }
}

document.addEventListener("click", e=>{
    const eye = e.target.closest("[data-eye]")
    if(eye){
        const input = eye.previousElementSibling
        input.type = input.type==="password" ? "text" : "password"
        eye.setAttribute("aria-pressed",String(input.type==="text"))
        eye.setAttribute("aria-label",input.type==="text"?"Скрыть пароль":"Показать пароль")
        return
    }
    const button = e.target.closest("[data-account]")
    if(button && session)return account(button.dataset.account)
})

function recover(error,retry){
    if(error.status===401)return boot()
    const stale = [403,409,413].includes(error.status)
    modal("Откроем текущий экран?",`<p></p><button class="primary fill" id="retry">${stale?"Обновить":"Повторить"}</button>`,false)
    panel.querySelector("p").textContent=message(error)
    panel.querySelector("#retry").onclick=()=>{
        panel.close()
        if(stale)boot()
        else retry()
    }
}

function show(body){
    if(!body.signedIn){
        invite = body.invitation; trial = body.trial
        return welcome()
    }
    active = body.view
    session = body.session
    document.title = "NeuroStep · " + (["player","finale","locked"].includes(active.screen)?"Занятие":"Семейный кабинет")
    if(active.screen==="locked"){
        const main = platform.querySelector("main")
        main.className = ""
        main.innerHTML = '<section class="boot"><h1>Занятие приостановлено</h1><button class="primary" data-account="unlock">Родителю</button></section>'
        return
    }
    const version = lifetime
    const send = async (_,event)=>{
        if(version!==lifetime)return
        if(["player","finale"].includes(active.screen) && ["edit","home"].includes(event.action)){
            // Re-enable pause, help and resume if the parent cancels the prompt.
            show(body)
            return account("unlock")
        }
        try{
            const result=await api("action",event)
            if(result.view?.screen==="player" && !["player","finale"].includes(active?.screen)){
                channel?.postMessage("changed")
            }
            if(version===lifetime)show(result)
        }catch(error){
            if(event.action==="voice" && !error.status && version===lifetime){
                return show({...body,view:{...body.view,sound:"",voice:Date.now(),waiting:false}})
            }
            if(version===lifetime)recover(error,()=>send(_,event))
        }
    }
    render({parentElement:platform,data:active,setTriggerValue:send})
}

async function boot(){
    // Keep the static status visible until the initial session check resolves.
    // Later session checks must still clear the previous user's screen immediately.
    if(lifetime===0 && platform.querySelector(".boot"))++lifetime
    else clear()
    const version=lifetime
    try{
        const data=await api("view")
        if(version===lifetime)show(data)
    }catch(error){
        if(version===lifetime)recover(error,boot)
    }
}
if(channel)channel.onmessage=()=>boot()
platform.saveDraft=payload=>api("autosave",payload)
platform.playback=revision=>api("playback",{revision}).catch(()=>{})
platform.addEventListener("change",async e=>{
    const input=e.target
    if(!input.dataset.supportStep)return
    try{
        await api("support-step",{choice:input.dataset.choice,step:Number(input.dataset.supportStep),support:input.value})
    }catch{input.closest("label").append(" Не удалось сохранить отметку.")}
})
document.addEventListener("visibilitychange",()=>{
    if(document.hidden)platform.querySelector("main")?.flushDraft?.()
})
window.addEventListener("pagehide",()=>{platform.querySelector("main")?.flushDraft?.();clear()})
setInterval(async()=>{
    if(!session||active?.screen!=="home"||!active?.prefs.notify||panel.open)return
    const current=lifetime
    try{
        const status=await api("alerts")
        if(current===lifetime && status.help)modal("Нужна помощь","<p>Ребёнок нажал «Нужна помощь». Подойдите к нему.</p>")
    }catch(error){if(error.status===401)boot()}
},10000)
window.addEventListener("pageshow",event=>{if(event.persisted)boot()})
boot()
if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{})
