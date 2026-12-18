export default function neurostep({parentElement, data: d, setTriggerValue}) {
    const root = parentElement.querySelector("main")
    const q = s => root.querySelector(s)
    const esc = s => String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;")
    const icons = {
        plus: "M12 5v14M5 12h14", back: "M11 5l-7 7 7 7M4 12h16",
        right: "M9 5l7 7-7 7", up:"M5 15l7-7 7 7", down:"M5 9l7 7 7-7",
        person:"M20 21a8 8 0 0 0-16 0M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
        check:"M4 12l5 5L20 6", sound:"M3 9h4l5-4v14l-5-4H3ZM16 8q4 4 0 8M19 5q7 7 0 14",
        play:"M6 4v16l14-8Z", repeat:"M4 10a8 8 0 1 1 1 7M4 4v6h6",
        bin:"M4 6h16M9 5V3h6v2M6 6l1 15h10l1-15M10 10v7M14 10v7",
        photo:"M3 4h18v16H3zM3 17l6-6 4 4 3-3 5 5M16 8h.1",
        stack:"M3 7l9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4",
        print:"M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6Z",
        home:"M3 11l9-8 9 8v10h-6v-7H9v7H3Z",
    }
    const ic = key => `<svg aria-hidden="true" viewBox="0 0 24 24" class="icon"><path d="${icons[key]}"/></svg>`
    const btn = (action, text, cls="", attr="") =>
        `<button type="button" class="${cls}" data-action="${action}" ${attr}>${text}</button>`
    const back = btn("home", ic("back")+"На главную","quiet")
    const logo = `<div class="logo"><img src="app/static/star.svg" alt="">Neuro<span>Step</span></div>`
    const parent = `<span class="parent">${ic("person")}Родителю</span>`
    const top = `<header>${d.screen==="home"?logo:back}${parent}</header>`
    const errors = `<div role="alert" class="error" ${d.error?"":"hidden"}>${esc(d.error)}</div>`
    const title = `<label>Название квеста<input id="title" maxlength="80" value="${esc(d.title)}" placeholder="Например, убрать игрушки"></label>`
    const count = n => `${n} ${n===1?"шаг":n<5?"шага":"шагов"}`
    const newBtn = btn("new",ic("plus")+"Создать квест","primary")
    const chips = ["Почистить зубы","Помыть руки","Собрать рюкзак","Одеться","Поход к врачу"]
    function home(){
        const card = c=>btn("open",`<span class="art"><img alt="" src="${c.image}"></span>
            <span class="desc"><span><strong>${esc(c.title)}</strong>
            <small>${ic("stack")}${count(c.count)}</small></span><i>${ic("right")}</i></span>`,
            "quest",`data-choice="${c.id}"`)
        const saved = d.cards.filter(c=>c.saved)
        return `${top}<section class="hero"><div><h1>Самостоятельность<br><em>шаг за шагом</em></h1>
            <p>Превратите повседневные дела в понятные<br class="wide"> квесты с картинками и озвучкой.</p>
            ${newBtn}</div><img alt="" class="hero-img" src="app/static/hero.svg"></section>${errors}
            ${saved.length?`<h2>Мои квесты</h2><div class="grid">${saved.map(card).join("")}</div>`:""}
            <h2>Готовые квесты</h2><div class="grid">${d.cards.filter(c=>!c.saved).map(card).join("")}
            ${btn("new",ic("plus")+"Создать новый квест","new-card")}</div>`
    }
    function create(){
        return `${top}<section class="paper narrow"><h1>Новый квест</h1><p>Какое дело разобьём на шаги?</p>
            ${title}<div class="chips">${chips.map(x=>btn("chip",x)).join("")}</div>
            <label>Детали <span>· необязательно</span><input id="details" maxlength="240" value="${esc(d.details)}" placeholder="Например, щётка синего цвета"></label>
            <p class="note">${d.online?"ИИ предложит от 5 до 8 шагов. Проверьте их перед показом ребёнку.":"Без ключа ИИ доступны готовые задачи и ручное создание."} Не указывайте личные данные.</p>
            ${errors}<div class="buttons">${btn("create",d.error?"Повторить":"Составить шаги","primary")}${btn("manual","Ввести вручную")}</div></section>`
    }
    function loading(){
        const n = d.total - d.pending
        return `${top}<section class="narrow paper center" aria-live="polite">
            <h1>${d.planning?"ИИ думает…":"Готовим картинки"}</h1>
            <p>${d.planning?"Разбиваем задачу на простые шаги":`Готово ${n} из ${d.total}`}</p>
            ${!d.planning?`<progress value="${n}" max="${d.total}"></progress>`:""}
            <div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></section>`
    }
    const rows = (d.rows || []).map(row=>({...row}))
    const iconBtn = (action, key, label, disabled=false) => btn(action,ic(key),"symbol",
        `aria-label="${label}" title="${label}" ${disabled?"disabled":""}`)
    function list(){
        return rows.map((s,i)=>`<article data-index="${i}">
            <div class="thumbnail">${s.image?`<img src="${s.image}" alt="${esc(s.text)}">`:ic("photo")}</div>
            <div class="fields"><label>Шаг ${i+1}<input maxlength="85" value="${esc(s.text)}" placeholder="Напишите одно действие"></label>
            ${s.missing?'<strong class="warn">Нужна картинка</strong>':""}
            <div class="buttons">${btn("redraw",ic("repeat")+(s.retry?"Повторить":"Перерисовать"),"link")}
            ${btn("upload",ic("photo")+"Свой файл","link")}</div></div>
            <div class="sort">${iconBtn("up","up","Выше",i===0)}${iconBtn("down","down","Ниже",i===rows.length-1)}
            ${iconBtn("remove","bin","Убрать шаг",rows.length<=1)}</div></article>`).join("")
    }
    function preview(){
        const stats = d.stats
        const most = Object.keys(stats).filter(k=>k.startsWith("back_")).sort((a,b)=>stats[b]-stats[a])[0]
        return `${top}<section class="editor"><h1>Проверьте шаги</h1>
            <p>Одно действие на карточке, до шести слов. Проверьте каждый рисунок.</p>
            ${title}${d.saved?`<p class="note">Прохождений — ${Number(stats.complete || 0)}${most?` · Чаще возвращаются с шага ${Number(most.slice(5))}`:""}</p>`:""}
            <label class="toggle"><input id="auto" type="checkbox" ${d.auto?"checked":""}>Озвучивать шаги автоматически</label>
            ${d.notice?`<p class="notice" role="status">${esc(d.notice)}</p>`:""}${errors}
            <div id="list">${list()}</div>
            <div class="buttons space">${btn("add",ic("plus")+"Добавить шаг","",rows.length>=8?"disabled":"")}
            ${d.saved?btn("delete",ic("bin")+"Удалить квест","danger"):""}</div>
            <div class="actions buttons"></div>
            <dialog><h2>Удалить квест?</h2><p>Он исчезнет из вашей библиотеки.</p><div class="buttons">${btn("cancel","Отмена")}${btn("confirm","Удалить","danger")}</div></dialog></section>`
    }
    function actions(){
        const ready = rows.every(s=>s.image && !s.missing)
        q(".actions").innerHTML = ready ?
            iconBtn("print","print","Скачать PDF")+btn("save","Сохранить")+btn("play",ic("play")+"Начать квест","primary") :
            btn("prepare",d.error || rows.some(s=>s.missing)?"Повторить":"Подготовить картинки","primary")
        q('[data-action=add]').disabled=rows.length>=8
    }
    function player(){
        const dots = Array.from({length:d.total},(_,i)=>`<i class="${i===d.index?"current":i<d.index?"done":""}">${i<d.index?"✓":""}</i>`).join("")
        return `<section class="player center"><header>${btn("edit",ic("back")+"Родителю","quiet")}
            <strong>Шаг ${d.index+1} из ${d.total}</strong></header>
            <div class="dots" aria-hidden="true">${dots}</div><img class="scene" alt="${esc(d.text)}" src="${d.image}">
            <h1>${esc(d.text)}</h1>${errors}<div class="controls">
            ${btn("voice",ic("sound")+"Послушать","listen")}
            ${btn("next",ic("check")+"Готово","primary next")}</div>
            <div role="status" class="voiceStatus"></div>${d.index?btn("previous",ic("back")+"Назад","quiet"):""}</section>`
    }
    function finale(){
        return `<section class="center narrow finale"><img src="app/static/win.svg" alt="Три звезды">
            <h1>Молодец!</h1><p>Все шаги пройдены!</p>
            <div class="buttons">${btn("again",ic("repeat")+"Ещё раз","primary")}${btn("home",ic("home")+"На главную")}</div></section>`
    }

    let sent=false
    const send = (action, info={})=>{
        if(sent)return
        sent=true
        setTriggerValue("action",{revision:d.revision, action, ...info})
    }
    const err = message=>{
        q(".error").hidden=false
        q(".error").textContent=message
        q(".error").scrollIntoView({block:"center"})
    }
    function say(){
        const status = q(".voiceStatus")
        const fail = ()=>{if(status) status.innerHTML="Озвучка недоступна. "+btn("voice","Повторить","link")}
        function local(){
            if(!window.speechSynthesis)return fail()
            speechSynthesis.cancel()
            const u=new SpeechSynthesisUtterance(d.text)
            u.lang="ru-RU"
            u.rate=.9
            u.onerror=fail
            speechSynthesis.speak(u)
        }
        if(d.sound){
            root.audio?.pause()
            root.audio=new Audio("data:audio/mpeg;base64,"+d.sound)
            root.audio.play().catch(()=>{if(root.last===pageId)local()})
        }else local()
    }
    function updateVoice(){
        if(d.waiting){
            q(".voiceStatus").textContent="Готовим озвучку…"
        }else if((d.sound!==undefined || (!d.enabled && d.auto)) && root.played!==d.voice){
            root.played=d.voice
            q(".voiceStatus").textContent=""
            say()
        }
    }
    const pageId=d.screen+(d.screen==="player"?d.index:"")
    if(d.screen!=="player")root.played=null
    const samePlayer=pageId===root.last && d.screen==="player" && q(".scene")
    if(!samePlayer){
        root.innerHTML=({home,create,preview,loading,player,finale}[d.screen]||(()=>errors+back))()
        if(d.screen==="preview"){
            actions()
            if(d.pdf){
                const a=document.createElement("a")
                a.href="data:application/pdf;base64,"+d.pdf
                a.download="NeuroStep.pdf"
                a.click()
            }
        }
        if(pageId!==root.last || d.error){
            root.scrollIntoView({block:"start"})
            if(d.error)q(".error")?.scrollIntoView({block:"center"})
        }
        root.last=pageId
    }
    if(d.screen==="player")updateVoice()
    clearTimeout(root.timer)
    if(d.waiting || d.screen==="loading")root.timer=setTimeout(()=>send("tick"),400)

    root.oninput = ev=>{
        const card=ev.target.closest("article")
        if(card){
            const step=rows[+card.dataset.index]
            step.text=ev.target.value
            step.retry=false
            step.image=""
            card.querySelector(".thumbnail").innerHTML=ic("photo")
            actions()
        }
    }
    root.onkeydown=e=>{
        if(d.screen==="create" && e.key==="Enter" && e.target.matches("input")){
            e.preventDefault()
            q("[data-action=create]").click()
        }
    }
    root.onclick = ev=>{
        const el=ev.target.closest("[data-action]")
        if(!el)return
        const a=el.dataset.action
        if(a==="chip"){
            q("#title").value=el.textContent
            q("#title").focus()
            return
        }
        if(a==="voice" && (d.sound || !d.enabled || d.waiting)){
            q(".voiceStatus").textContent=""
            return say()
        }
        if(d.screen==="player" && a!=="voice"){
            root.audio?.pause()
            window.speechSynthesis?.cancel()
        }
        const payload={title:q("#title")?.value, details:q("#details")?.value,
            choice:el.dataset.choice, index:d.index}
        if(d.screen!=="preview"||a==="home")return send(a,payload)
        const i=Number(el.closest("article")?.dataset.index)
        if(a==="delete")return q("dialog").showModal()
        if(a==="cancel")return q("dialog").close()
        if(a==="confirm")return send("delete")
        if(["up","down","add","remove"].includes(a)){
            let target=i
            if(a==="add"){
                target=rows.length
                rows.push({id:"",text:""})
            }else if(a==="remove")rows.splice(i,1)
            else{
                target=i+(a==="up"?-1:1)
                rows.splice(target,0,rows.splice(i,1)[0])
            }
            q("#list").innerHTML=list()
            actions()
            q(`[data-index="${Math.min(target,rows.length-1)}"] input`)?.focus()
            return
        }
        Object.assign(payload,{auto:q("#auto").checked,index:i,
            rows:rows.map(({id,text})=>({id,text}))})
        if(a==="upload"){
            const input=document.createElement("input")
            input.type="file"
            input.accept="image/jpeg,image/png"
            input.onchange=async()=>{
                try{
                    const file=input.files[0]
                    if(!file || file.size>12000000)throw Error()
                    const bitmap=await createImageBitmap(file)
                    const canvas=document.createElement("canvas")
                    canvas.width=canvas.height=1024
                    const ctx=canvas.getContext("2d")
                    ctx.fillStyle="#fff"
                    ctx.fillRect(0,0,1024,1024)
                    const scale=1024/Math.max(bitmap.width,bitmap.height)
                    const w=bitmap.width*scale,h=bitmap.height*scale
                    ctx.drawImage(bitmap,(1024-w)/2,(1024-h)/2,w,h)
                    bitmap.close()
                    send(a,{...payload,file:canvas.toDataURL("image/jpeg",.94).split(",")[1]})
                }catch{err("Выберите PNG или JPEG до 12 МБ.")}
            }
            input.click()
        }else send(a,payload)
    }
}
