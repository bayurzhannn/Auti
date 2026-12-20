import render from "./view.js"

const platform = document.querySelector("#platform")
const panel = document.querySelector("#panel")
panel.addEventListener("close",()=>{ if(!panel.open)panel.replaceChildren() })
const channel = "BroadcastChannel" in window ? new BroadcastChannel("neurostep") : null
const mark = '<div class="logo"><img src="/app/static/mark.svg" width="34" height="34" alt="">Neuro<span>Step</span></div>'
const arrow = '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="M3 12h17m-7-7 7 7-7 7"/></svg>'
const failure = '<div role="alert" class="problem" hidden></div>'
let session, active, lifetime = 0, invite = false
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

function profile(){
    modal("Мой аккаунт", `<p id="identity"></p>
      ${active.organizer?'<button type="button" class="fill primary" data-account="report">Кабинет организатора</button>':""}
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

function account(action){
    if(action==="profile")return profile()
    if(action==="report")return report()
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
            invite = body.invitation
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
        invite = body.invitation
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
