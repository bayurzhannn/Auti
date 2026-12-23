export default function neurostep({parentElement, data: d, setTriggerValue}) {
    const root = parentElement.querySelector("main")
    const q = s => root.querySelector(s)
    const esc = s => String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;")
    const icons = {
        logout:"M10 4H4v16h6M9 12h12m-5-5 5 5-5 5",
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
    Object.assign(icons,{
        shapes:"M9 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 12h9v9h-9zM14 8l4-6 4 6zM2 20l5-7 4 7z",
        download:"M12 3v11M7 10l5 5 5-5M4 15v5h16v-5",
        camera:"M3 7h4l2-3h6l2 3h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
        film:"M3 5h13v14H3zM16 10l6-4v12l-6-4Z",
        books:"M3 4h5v16H3zM8 4h5v16H8zM14 5l4-1 4 15-4 1zM3 15h10",
        day:"M3 6q0-1 2-1h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2zM7 3v4M17 3v4M3 10h18M8 15l3 3 5-5",
        chart:"M4 20V11h3v9zM11 20V4h3v16zM18 20V8h3v12z",
        heart:"M12 21C7 17 2 13 2 8a5 5 0 0 1 10-1 5 5 0 0 1 10 1c0 5-5 9-10 13z",
        settings:"M4 7h4M12 7h8M4 17h9M17 17h3M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
        search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
        go:"M13 5l7 7-7 7M4 12h16", close:"M6 6l12 12M6 18L18 6",
        pause:"M7 5v14M17 5v14",help:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3Q12 12 12 14M12 17v.2",
        sun:"M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1 1M18 18l1 1M5 19l1-1M18 6l1-1",
        shield:"M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-5"
    })
    const attr=(label)=>`aria-label="${label}" title="${label}"`
    const iconBtn=(action,key,label,disabled=false)=>btn(action,ic(key),"symbol",`${attr(label)} ${disabled?"disabled":""}`)
    const back=btn("home",ic("back")+"Назад","quiet")
    const logo=`<div class="logo"><img src="app/static/mark.svg" alt="">Neuro<span>Step</span></div>`
    const top=`<header class="back">${back}${logo}<span class="parent">${ic("person")}Родителю</span></header>`
    const errors=`<div role="alert" class="error" ${d.error?"":"hidden"}>${esc(d.error)}</div>`
    const title=`<label>Название квеста<input id="title" maxlength="80" value="${esc(d.title)}" placeholder="Например, убрать игрушки"></label>`
    const count=n=>`${n} ${n===1?"шаг":n<5?"шага":"шагов"}`
    const newBtn=btn("new",ic("plus")+"Создать квест","primary")
    const chips=["Почистить зубы","Помыть руки","Собрать рюкзак","Одеться","Поход к врачу"]
    const prefs=d.prefs||{}
    const rows=(d.rows||[]).map(r=>({...r}))
    const tabs={home:["books","Библиотека"],day:["day","Мой день"],progress:["chart","Прогресс"]}
    const tab=Object.hasOwn(tabs,d.tab)?d.tab:"home"
    const cards=d.cards||[]
    const cardById=id=>cards.find(c=>c.id===id)
    const plan=(d.plan||[]).map(cardById).filter(Boolean)
    const remaining=plan.filter(c=>!d.done.includes(c.id))
    const choices=(items,val)=>Object.entries(items).map(([id,label])=>
        `<option value="${esc(id)}" ${val===id?"selected":""}>${esc(label)}</option>`).join("")
    const voice=value=>`<label>Озвучка шагов<select id="voice">${choices({button:"По кнопке",off:"Без звука",auto:"Автоматически"},value)}</select></label>`
    const toggle=(id,label,on)=>`<label class="toggle"><input id="${id}" type="checkbox" ${on?"checked":""}>${label}</label>`
    // Keep audio and original video files out of the app. Only the frames below
    // can appear in the silent loop, after the local check and adult review.
    async function sampleVideo(file){
        if(file.type==="image/gif" || /\.gif$/i.test(file.name)){
            const gif=await new Promise((resolve,reject)=>{
                const reader=new FileReader()
                reader.onload=()=>resolve(reader.result.split(",")[1])
                reader.onerror=reject
                reader.readAsDataURL(file)
            })
            return {gif}
        }
        const video=document.createElement("video")
        video.muted=true
        video.playsInline=true
        video.preload="auto"
        const wait=name=>new Promise((resolve,reject)=>{
            const finish=error=>{
                video.removeEventListener(name,ready)
                video.removeEventListener("error",failed)
                clearTimeout(limit)
                if(error)reject(Error())
                else resolve()
            }
            const ready=()=>finish(false),failed=()=>finish(true)
            const limit=setTimeout(failed,5000)
            video.addEventListener(name,ready)
            video.addEventListener("error",failed)
        })
        const url=URL.createObjectURL(file)
        try{
            const ready=wait("loadeddata")
            video.src=url
            await ready
            const duration=Math.round(video.duration*1000)
            if(!Number.isFinite(duration)||duration<250||duration>6000)throw Error()
            const canvas=document.createElement("canvas")
            canvas.height=canvas.width=480
            const ctx=canvas.getContext("2d")
            const scale=480/Math.max(video.videoWidth,video.videoHeight)
            const width=video.videoWidth*scale,height=video.videoHeight*scale
            const frames=[], count=Math.floor(duration/125)
            for(let i=0;i<count;i++){
                if(i){
                    const next=wait("seeked")
                    video.currentTime=video.duration*i/count
                    await next
                }
                ctx.fillStyle="white"
                ctx.fillRect(0,0,480,480)
                ctx.drawImage(video,(480-width)/2,(480-height)/2,width,height)
                frames.push(canvas.toDataURL("image/jpeg",.9).split(",")[1])
            }
            return {duration,frames}
        }finally{
            video.removeAttribute("src")
            video.load()
            URL.revokeObjectURL(url)
        }
    }
    function clipButton(){
        return btn("loop",ic("play")+"Показать видео","movie",'aria-pressed="false"')
    }
    function toggleLoop(el,playing){
        const modal=el.closest(".inspect")
        const item=modal?rows[Number(modal.dataset.index)]:d
        const img=modal?modal.querySelector("img"):q(".scene")
        img.src=playing?item.clip:item.image
        el.setAttribute("aria-pressed",String(playing))
        el.innerHTML=playing?ic("pause")+"Остановить":ic("play")+"Показать видео"
    }
    function format(value){
        return `<fieldset class="format"><legend>Готовые карточки</legend><div>${[["photo","Фото","photo"],["symbols","Пиктограммы","shapes"]].map(([id,text,icon])=>
            `<label><input type="radio" name="format" value="${id}" ${value===(id==="symbols")?"checked":""}>
            <span>${ic(icon)}${text}</span></label>`).join("")}</div></fieldset>`
    }
    function brush(color,model){
        return `<fieldset><legend>Цвет щётки</legend><div class="palette">${Object.entries({mint:"Мятная",blue:"Синяя",pink:"Розовая"}).map(([id,name])=>
            `<label><input type="radio" name="color" value="${id}" ${color===id?"checked":""}><span><i class="${id}"></i>${name}</span></label>`).join("")}</div></fieldset>
            ${d.screen==="preview"&&d.symbols?"":toggle("model","На фото показать макет зубов",model)}`
    }
    const soundTest=value=>`<div class="soundTest" ${value==="off"?"hidden":""}>
        ${d.enabled?"<small>Озвучка через Edge TTS. Текст шага отправляется в сервис при прослушивании.</small>":
            btn("soundcheck",ic("sound")+"Проверить голос устройства","link")}
        <small role="status"></small></div>`
    // Ask for the installed voices early. Some browsers populate this list asynchronously.
    const systemVoice=()=>window.speechSynthesis?.getVoices().find(v=>v.localService && /^ru([-_]|$)/i.test(v.lang))
    if(!d.enabled)systemVoice()
    function stopSpeech(){
        clearTimeout(root.speechTimer)
        root.narration=null
        window.speechSynthesis?.cancel()
    }
    function speakLocal(text,fail,done){
        stopSpeech()
        try{
            const voice=systemVoice()
            if(!voice)return fail()
            const speech=new SpeechSynthesisUtterance(text)
            speech.lang="ru-RU"
            speech.voice=voice
            speech.rate=(prefs.speed??90)/100
            speech.volume=(prefs.volume??75)/100
            root.narration=speech
            const finish=callback=>{
                if(root.narration!==speech)return
                root.narration=null
                clearTimeout(root.speechTimer)
                callback?.()
            }
            root.speechTimer=setTimeout(()=>{
                if(root.narration!==speech)return
                finish(fail)
                window.speechSynthesis?.cancel()
            },done?5000:16000)
            if(d.screen==="player")speech.onstart=()=>parentElement.playback?.(d.revision)
            speech.onerror=()=>finish(fail)
            speech.onend=()=>finish(done)
            speechSynthesis.speak(speech)
        }catch{stopSpeech();fail()}
    }
    function settings(){
        return `<dialog class="settings"><div class="line"><h2>Настройки семьи</h2>${iconBtn("cancel","close","Закрыть")}</div>
            <p>Для всех квестов вашей семьи.</p>${format(prefs.symbols)}
            <div class="settingsPair">${voice(prefs.voice)}
            <label>Награда в конце<select id="reward">${choices({star:"Звезда",check:"Галочка",plain:"Только текст"},prefs.reward)}</select></label></div>
            <div class="settingsPair">
              <label>Громкость<select id="volume">${choices({25:"25 %",50:"50 %",75:"75 %",100:"100 %"},String(prefs.volume??75))}</select></label>
              <label>Скорость<select id="speed">${choices({70:"0,7×",90:"0,9×",100:"1×",110:"1,1×"},String(prefs.speed??90))}</select></label>
            </div>${soundTest(prefs.voice)}
            ${toggle("notify","Сообщать о просьбе о помощи в открытом кабинете на другом устройстве",prefs.notify)}
            ${toggle("calm","Без анимации интерфейса",prefs.calm)}${toggle("large","Крупный текст в плеере",prefs.large)}
            ${toggle("after","Показать следующий шаг текстом",prefs.next)}
            <h3>Для новых квестов о чистке зубов</h3>${brush(prefs.color,prefs.model)}
            <p class="note">Видео без звука. Движение начинается по нажатию. Встроенные карточки всегда без лиц.</p>
            ${btn("settings","Сохранить настройки","primary fill")}</dialog>`
    }
    function home(){
        return `<div class="workspace"><aside class="rail">${logo}
            <nav>${Object.entries(tabs).map(([id,[icon,text]])=>
                btn("home",ic(icon)+text,id===tab?"active":"",`data-tab="${id}" ${id===tab?'aria-current="page"':""}`)).join("")}</nav>
            <div class="railEnd">${btn("guide",ic("help")+"<span>Как пользоваться</span>","quiet",attr("Как пользоваться"))}
            ${btn("options",ic("settings")+"<span>Настройки семьи</span>","quiet",attr("Настройки семьи"))}
            <div class="profileRow">
              <button type="button" data-account="profile" class="quiet" aria-label="Мой аккаунт" title="Мой аккаунт">${ic("person")}<span>${esc(d.login)}</span></button>
              <button type="button" data-account="logout" class="quiet" aria-label="Выйти" title="Выйти">${ic("logout")}</button>
            </div></div>
            </aside><section class="shelf">${errors}${{home:library,day,progress}[tab]()}</section></div>
            ${settings()}<dialog class="guide"><div class="line"><h2>Первый квест</h2>${iconBtn("cancel","close","Закрыть")}</div>
            <h3>1. Выберите знакомое дело</h3><p>Откройте карточку и проверьте действия по порядку. Нажмите на картинку, чтобы увеличить её.</p>
            <h3>2. Подберите изображения</h3><p>Выберите фото или пиктограммы. «По фото дома» поможет оформить всю серию. К отдельному шагу можно добавить свой снимок или короткое видео.</p>
            <h3>3. Подготовьте экран</h3><p>В настройках семьи выберите звук, размер текста и вид награды. Передайте устройство ребёнку после нажатия «Начать квест».</p>
            <p class="note">«Нужна помощь» предлагает показать экран взрослому рядом. Приложение не рассылает уведомления. Квесты и история доступны через семейный аккаунт. Для выхода из детского режима нужен пароль взрослого.</p></dialog>`
    }
    const filters={all:"Все",ready:"Готовые",own:"Мои",star:"Избранное"}
    function library(){
        const resume=cards.find(c=>c.saved && d.resume[c.id]>0 && d.resume[c.id]<c.count)
        return `<header class="libraryHead"><h1>Библиотека</h1>
            <label class="search">${ic("search")}<input type="search" aria-label="Найти квест" placeholder="Поиск по квестам" value="${esc(root.term)}"></label>
            ${newBtn}</header>
            <section class="hero"><div><div class="kicker">Фотостудия</div><h2>Квест по фото дома</h2>
            <p>Сфотографируйте знакомое место и проверьте, как выглядит каждый шаг.</p>
             <div class="heroButtons">${btn("ref_start",ic("camera")+"Начать по фото","primary")}${btn("ref_example","Посмотреть пример"+ic("go"),"link")}</div></div></section>
            ${d.hasDraft?btn("recover_draft",ic("books")+"Открыть последний черновик","resumeRow"):""}
            ${d.prepared?.length?`<section class="preparedSeries"><h2>На проверку</h2>
                ${d.prepared.map(title=>btn("ref_prepared",esc(title)+ic("go"),"quiet",`data-preset="${esc(title)}"`)).join("")}</section>`:""}
            ${resume?btn("open",`<img alt="" src="${resume.image}"><span><small>Продолжить с шага ${d.resume[resume.id]+1} из ${resume.count}</small>${esc(resume.title)}</span>${ic("go")}`,"resumeRow",`data-choice="${esc(resume.id)}"`):""}
            <div class="catalog"><div class="filters">${Object.entries(filters).map(([key,text])=>
                btn("filter",text,"",`data-filter="${key}"`)).join("")}</div>
            <span class="amount" aria-live="polite"></span></div><div class="grid"></div>
            ${d.trash?.length?`<details class="recycle"><summary>Корзина · 30 дней</summary>${d.trash.map(item=>btn("undelete","Восстановить · "+esc(item.title),"fill",`data-choice="${esc(item.id)}"`)).join("")}</details>`:""}`
    }
    const layers={brush:"Щётка",cup:"Стакан",wall:"Стена"}
    const modes={
        colors:["На фоне вашего фото","Оставим один фон на всех шагах. Цвет щётки возьмём со снимка. Руки и форма щётки взяты из готовой серии."],
        quick:["На фоне вашего фото","На каждом шаге покажем действие из готовой серии на фоне вашего снимка. Всё обрабатывается на сервере NeuroStep."],
        example:["Готовый пример",""],
        cloud:["Создать действия в этой комнате","OpenAI создаст по снимку единую серию. Ребёнок увидит по одному действию. Детали могут отличаться."]
    }
    function consent(count){
        return `<div class="permission"><b>Обработка в OpenAI</b>
            <p>Будет отправлен снимок без метаданных и текст каждого создаваемого шага. ${count===1?"Один платный запрос.":`До ${count} платных запросов.`} Остановка не отменит уже отправленные запросы.</p>
            ${toggle("detailed","Высокая детализация. Подготовка может занять больше времени и стоить дороже.",d.detailed)}
            ${toggle("consent","На фото нет людей, документов и личных данных. Разрешаю отправку в OpenAI для этой серии.",false)}</div>`
    }
    const pointInfo={
        faucet:["Носик крана","Укажите, откуда течёт вода."],
        lever:["Ручка крана","Отметьте место, где пальцы касаются ручки."],
        drain:["Слив","Укажите слив на дне раковины."],
        rim:["Стакан","Отметьте середину ближнего края стакана, за которым скроется ручка щётки."]
    }
    const points={...d.points}, edits={}
    function showPoint(message){
        const key=q("#pointTarget").value, point=points[key], marker=q("#tapMarker")
        marker.hidden=!point
        if(point){
            marker.style.left=point[0]*100/1024+"%"
            marker.style.top=point[1]*100/1024+"%"
        }
        q("#tapStatus").textContent=message||pointInfo[key][1]
    }
    function setPoint(point){
        const key=q("#pointTarget").value
        if(point){
            const [x,y]=point, [x0,y0,x1,y1]=d.limits[key]
            if(x<x0||x>x1||y<y0||y>y1)return showPoint("Слишком близко к краю. Оставьте место для рук.")
            if(["lever","drain"].includes(key)&&!points.faucet)return showPoint("Сначала отметьте носик крана.")
            if(key==="lever"&&(y>=points.faucet[1]||Math.abs(x-points.faucet[0])>340))
                return showPoint("Укажите ручку над носиком крана.")
            if(key==="drain"&&(y<points.faucet[1]+90||Math.abs(x-points.faucet[0])>250))
                return showPoint("Укажите слив в чаше ниже крана.")
        }
        points[key]=edits[key]=point
        if(key==="faucet"){
            for(const other of ["lever","drain"])if(other in points)points[other]=edits[other]=null
        }
        showPoint(point?"Готово. Можно уточнить другую метку или подготовить серию.":"Метка снята.")
    }
    function reference(){
        const busy=["analysis","render","unpack","generate"].includes(d.phase)
        const header=`<header class="back">${btn("ref_exit",ic("back")+"Назад","quiet")}${logo}<span class="parent">Родителю</span></header>`
        if(busy)return `${header}<section class="working paper" aria-live="polite">
            <h1>${d.phase==="analysis"?"Проверяем снимок":d.phase==="unpack"?"Проверяем фотографии":"Готовим серию"}</h1>
            ${d.phase==="generate"?`<p>Создаём все действия по вашему снимку одним запросом. Затем проверим каждый кадр.</p>`:d.phase==="unpack"?`<p>Разделяем лист на шаги и проверяем каждый кадр на наличие лиц.</p>`:d.phase==="analysis"?`<p>Проверка лиц и поиск предметов на сервере NeuroStep.</p>`:`<p>Обработано ${d.finished} из ${d.targetCount}</p><progress value="${d.finished}" max="${d.targetCount}"></progress>`}
            ${btn("ref_back","Остановить")}</section>`
        if(d.phase==="review"){
            const prepared=d.mode==="prepared"
            const source=prepared?"Образец обстановки":d.mode==="example"?"Пример на вымышленном снимке":"Исходный снимок"
            const name=d.mode==="example"?d.title+" (пример)":d.title.endsWith(" (дома)")?d.title.slice(0,70)+" 2":d.title.slice(0,72)+" (дома)"
            return `${header}<section class="proof"><h1>Проверьте серию</h1>
                <div class="sourceProof"><img src="${d.photo}" alt="${source}">
                <div><small>${source} · ${esc(d.title)}</small>
                ${prepared?`<p>Серия создана по образцу. Детали могут отличаться.${d.title==="Почистить зубы"?" Чистка показана на учебном макете.":""}</p>`:""}
                <p>${d.fallback?esc(d.fallback):["colors","quick"].includes(d.mode)?"Проверьте, что предметы не двоятся, а руки касаются нужного места.":"Сравните кадры со снимком. Проверьте, что предметы узнаваемы, а руки показывают нужное действие."} Нажмите на кадр для сравнения.</p>
                ${d.fallback?btn("ref_back","Уточнить на снимке"+ic("go"),"link"):""}
                ${d.mode==="example"?btn("ref_example","Другой пример"+ic("go"),"link",`data-preset="${d.title==="Помыть руки"?"Почистить зубы":"Помыть руки"}"`):""}</div></div>${errors}
                ${d.actionScale?`<div class="actionScale" role="group" aria-label="Размер рук и предметов">
                    <strong>Размер рук и предметов</strong>
                    <div>${[[82,"Меньше"],[100,"Авто"],[118,"Крупнее"]].map(([value,label])=>
                        btn("ref_scale",label,"",`data-percent="${value}" aria-pressed="${d.actionScale===value}"`)).join("")}</div></div>`:""}
                <div class="proofGrid${d.series.length===6?" six":""}">${d.series.map((s,i)=>`<div class="proofCard">
                    ${s.image?btn("zoom",`<img loading="lazy" decoding="async" src="${s.image}" alt="${esc(s.text)}">${ic("search")}`,"enlarge",`data-at="${i}"`):`<div class="problem">${esc(s.error)}</div>`}
                    <span>${s.number}. ${esc(s.text)}</span></div>`).join("")}</div>
                ${d.kept?`<p class="note">Сохранили без изменений ${count(d.kept)} с вашими фото и видео.</p>`:""}
                ${d.failed?`<div class="paper tryAgain"><h2>Не все кадры готовы</h2><p>Исходный квест не изменён. Можно повторить только недостающие кадры или вернуться к настройкам.</p>
                    ${d.mode==="cloud"?consent(d.failed):""}
                    <div class="buttons">${btn("ref_back","К настройкам")}${btn("ref_retry","Повторить","primary")}</div></div>`:
                    `<div class="paper sign"><label>Название копии<input id="copyName" value="${esc(root.scalingName??name)}" maxlength="80"></label>
                    ${toggle("confirmPhotos","Все кадры проверены. Обстановка знакома, лиц нет, действия понятны и безопасны для ребёнка.",false)}
                    <div class="buttons reviewActions">${btn("ref_back",prepared?"Собрать заново":"Изменить","quiet")}${btn("ref_commit","Сохранить копию")}${btn("ref_play",ic("play")+"Сохранить и начать","primary")}</div></div>`}
                <dialog class="inspect proofZoom"><div class="line"><h2></h2>${iconBtn("cancel","close","Закрыть")}</div>
                    <div class="compareScenes"><figure><img alt=""><figcaption>Кадр для ребёнка</figcaption></figure>
                    <figure><img src="${d.photo}" alt="${source}"><figcaption>${source}</figcaption></figure></div><p></p>
                    <div class="line">${btn("zoomPrev",ic("back")+"Назад")}${btn("zoomNext","Дальше"+ic("go"),"primary")}</div></dialog></section>`
        }
        const selected=d.modes.includes(d.mode)?d.mode:d.modes[0]
        const connected=d.modes.includes("cloud")
        const sample=d.fromHome&&["Помыть руки","Почистить зубы"].includes(d.title)
        const note="Используем ваш снимок как общий фон для фотографий действий."
        const camera=`<div class="cameraRow">${btn("ref_camera",ic("camera")+"Снять на камеру","fill")}</div>`
        return `${header}<section class="reference"><h1>Квест по фото дома</h1>
            <p>${d.photo?"Проверьте снимок перед подготовкой.":"Выберите дело и добавьте один снимок знакомого места."}</p>${errors}
            <div class="refSplit">
            <aside class="paper chooseRef">${d.fromHome?`<label>Квест<select id="preset">${choices(Object.fromEntries(d.presets.map(x=>[x,x])),d.title)}</select></label>`:`<h2>${esc(d.title)}</h2>`}
            ${d.kept?`<p class="note">Ваши фото и видео останутся на месте. Подготовим ${count(d.targetCount)}.</p>`:""}
            ${!d.modes.length?`<div class="shotTips"><h3>Нужны свои кадры</h3><p>Для этих фраз нет готовой серии. Вернитесь в редактор и нажмите «Своё фото» у нужных шагов.</p>${btn("ref_exit","К шагам","primary fill")}</div>`:!d.photo?`<div class="shotTips"><h3>Что включить в кадр</h3><p>${esc(d.tip)}</p>
            <small>Проверьте, что в кадре нет людей, отражений и документов.</small></div>
            <div class="photoNote">${connected?"После проверки вы сможете выбрать создание новых сцен в этой комнате.":note+" Серия появится автоматически."}</div>
            ${sample?btn("ref_example","Посмотреть пример"+ic("go"),"link",`data-preset="${esc(d.title)}"`):""}`:`
            ${d.modes.length>1?`<fieldset class="methods"><legend>Подготовка</legend>
                ${d.modes.map(k=>`<label><input name="method" type="radio" value="${k}" ${selected===k?"checked":""}><span><b>${modes[k][0]}</b><small>${modes[k][1]}</small></span></label>`).join("")}
                </fieldset>`:`<p class="photoNote">${esc(modes[selected][1])}</p>`}
            ${d.modes.includes("colors")?`<div class="samples">
                <h3>Цвета серии</h3><p>${d.detected?"Проверьте предложенные цвета.":"Цвет щётки нужно проверить."} Выберите предмет и нажмите на него на фото или измените цвет в кружке.</p>
                <div class="sampleRow">${Object.entries(layers).map(([key,label])=>`<div data-layer="${key}" class="${key==="brush"?"picked":""}">
                    <input type="color" aria-label="Цвет, ${label}" value="${esc(d.colors[key])}">${btn("layer",label,"link",`aria-pressed="${key==="brush"}"`)}</div>`).join("")}</div></div>`:""}
            ${d.teachingModel!=null?toggle("teachingModel","Показать чистку на учебном макете зубов",d.teachingModel):""}
            ${connected?`<div id="remote" ${selected!=="cloud"?"hidden":""}>${consent(1)}</div>`:""}
            ${btn("ref_generate","Подготовить серию"+ic("go"),"primary fill")}
            <small>Сохранение только после вашей проверки.</small>`}
            </aside>
            ${d.modes.length?`<div class="refPhoto">
            ${d.photo?`<div class="sampleArea"><img src="${d.photo}" id="swatchPhoto" alt="Снимок для серии"></div>
                ${d.crop?`<details class="faucetEdit" ${selected==="cloud"?"hidden":""} ${d.fallback?"open":""}>
                    <summary>Уточнить положение предметов</summary>
                    <label>Метка для всей серии<select id="pointTarget">${choices(Object.fromEntries(
                        Object.keys(points).map(k=>[k,pointInfo[k][0]])),Object.keys(points)[0])}</select></label>
                    <small role="status" id="tapStatus">${pointInfo[Object.keys(points)[0]][1]}</small>
                    <div class="pointView"><img src="${d.crop}" alt="Уточните место действия на снимке" id="tapPhoto">
                        <span aria-hidden="true" id="tapMarker" hidden></span></div>
                    ${btn("clearFaucet","Убрать метку","link")}</details>`:""}
                <div class="line"><small>Исходный снимок</small>${btn("ref_upload","Заменить","link")}</div>`
                :btn("ref_upload",`${ic("photo")}<b>Выбрать фотографию</b><small>JPEG до 12 МБ · PNG до 12 МБ</small>`,"drop")}
                ${camera}
                <div class="localNote">${ic("shield")}<span>${connected?"Отправка в OpenAI возможна только с отдельного согласия.":"Фото обрабатывается на сервере NeuroStep. Передача в облако отключена."}</span></div>
                </div>`:""}</div></section>`
    }
    function openPicker(input){
        // Keep the input attached until the native picker returns. Embedded
        // browsers can lose a detached node while the chooser is open.
        q("input[data-picker]")?.remove()
        input.dataset.picker="true"
        input.hidden=true
        input.addEventListener("cancel",()=>input.remove(),{once:true})
        input.addEventListener("change",()=>input.remove(),{once:true})
        root.append(input)
        input.click()
    }
    function pickPhoto(camera=false, stepPayload=null){
        const submit=file=>stepPayload?send("upload",{...stepPayload,file}):send("ref_upload",{file})
        const input=document.createElement("input")
        input.type="file"
        input.accept="image/jpeg,image/png"
        if(camera)input.setAttribute("capture","environment")
        input.onchange=async()=>{
            const file=input.files[0]
            if(!file||!root.isConnected||root.last!==pageId)return
            if(file.size>12000000)return err("Выберите снимок до 12 МБ.")
            let bitmap
            const trigger=q("[data-action=ref_upload]")
            const label=trigger?.querySelector("b")||trigger
            const previous=label?.textContent
            if(label)label.textContent="Проверяем снимок…"
            root.inert=true
            try{
                if(trigger)trigger.setAttribute("aria-busy","true")
                const header=new Uint8Array(await file.slice(0,8).arrayBuffer())
                if(!((header[0]===255&&header[1]===216)||(header[0]===137&&header[1]===80)))throw Error()
                // Keep PNGs intact for the server's animated-image check.
                if(header[0]===137&&file.size<=12000000){
                    const raw=await new Promise((resolve,reject)=>{
                        const reader=new FileReader()
                        reader.onload=()=>resolve(reader.result)
                        reader.onerror=reject
                        reader.readAsDataURL(file)
                    })
                    return submit(raw.split(",")[1])
                }
                if(header[0]===137)throw Error()
                bitmap=await createImageBitmap(file,{imageOrientation:"from-image"})
                if(Math.min(bitmap.width,bitmap.height)<240)throw Error()
                const scale=Math.min(1,2048/Math.max(bitmap.width,bitmap.height))
                const canvas=document.createElement("canvas")
                canvas.width=Math.round(bitmap.width*scale)
                canvas.height=Math.round(bitmap.height*scale)
                const ctx=canvas.getContext("2d")
                ctx.imageSmoothingQuality="high"
                ctx.drawImage(bitmap,0,0,canvas.width,canvas.height)
                submit(canvas.toDataURL("image/jpeg",.94).split(",")[1])
            }catch{
                root.inert=false
                if(label)label.textContent=previous
                err("Выберите JPEG до 12 МБ или PNG до 12 МБ. Короткая сторона от 240 пикселей.")
            }finally{
                bitmap?.close()
                trigger?.removeAttribute("aria-busy")
            }
        }
        openPicker(input)
    }
    function zoomRef(i){
        const modal=q(".proofZoom"), entry=d.series[i]
        if(!entry?.image)return
        modal.dataset.at=i
        modal.querySelector("h2").textContent=`Шаг ${entry.number}`
        modal.querySelector("img").src=entry.image
        modal.querySelector("img").alt=entry.text
        modal.querySelector("p").textContent=entry.text
        modal.querySelector("[data-action=zoomPrev]").disabled=!d.series[i-1]?.image
        modal.querySelector("[data-action=zoomNext]").disabled=!d.series[i+1]?.image
        if(!modal.open)modal.showModal()
    }
    function pixel(e){
        const img=e.target
        const field=q(".picked input")
        if(!field||field.closest("[hidden]")||!img.complete||!img.naturalWidth)return
        const r=img.getBoundingClientRect()
        const ctx=document.createElement("canvas").getContext("2d")
        ctx.drawImage(img,Math.floor((e.clientX-r.left)*img.naturalWidth/r.width),Math.floor((e.clientY-r.top)*img.naturalHeight/r.height),1,1,0,0,1,1)
        const data=ctx.getImageData(0,0,1,1).data
        field.value="#"+[...data].slice(0,3).map(n=>n.toString(16).padStart(2,"0")).join("")
    }
    function updateGrid(){
        const filter=root.filter||"all"
        for(const b of root.querySelectorAll("[data-filter]"))b.setAttribute("aria-pressed",b.dataset.filter===filter)
        const term=(root.term||"").trim().toLowerCase().replaceAll("ё","е")
        const matches=c=>{
            const words=(c.title+" "+c.keywords).toLowerCase().replaceAll("ё","е")
            return term.split(/\s+/).every(token=>words.includes(token))
        }
        const filtered=cards.filter(c=>({all:!c.duplicate,star:d.stars.includes(c.id),own:c.saved,ready:!c.saved})[filter]
            &&matches(c))
        const n=filtered.length
        q(".amount").textContent=n+" "+(n%100>10&&n%100<15?"квестов":n%10===1?"квест":n%10>=2&&n%10<=4?"квеста":"квестов")
        const message=term?"По этому запросу квестов нет.":filter==="star"?"Нажмите на сердечко рядом с любимым квестом.":"Здесь появятся ваши сохранённые квесты."
        q(".grid").innerHTML=filtered.map(c=>{
            const star=d.stars.includes(c.id), pos=d.resume[c.id]
            return `<div class="tile">${btn("open",`<span class="art${c.symbol?" symbol":""}"><img loading="lazy" decoding="async" alt="" src="${c.image}">${pos?`<b>Продолжить с шага ${pos+1}</b>`:""}</span>
                <span class="desc"><span><strong>${esc(c.title)}</strong><small>${ic("stack")}${count(c.count)}${c.saved?" · Мой квест":""}</small></span>
                <i>${ic("right")}</i></span>`,"quest",`data-choice="${esc(c.id)}"`)}
                ${btn("star",ic("heart"),"heart",`aria-pressed="${star}" data-choice="${esc(c.id)}" ${attr(star?"Убрать из избранного":"В избранное")}`)}</div>`
        }).join("")+(!filtered.length?`<p class="empty">${message}</p>`:"")+
            (term||filter==="star"?"":btn("new",ic("plus")+"Создать новый квест","new-card"))
    }
    function schedules(){
        if(!d.slotNames)return ""
        const saved=Object.entries(d.templates)
        const full=saved.length>=d.planLimit
        const names=Object.fromEntries(Object.entries(d.slotNames).filter(([key])=>!full||d.templates[key]))
        const first=Object.keys(names).find(key=>!d.templates[key])||saved[0]?.[0]
        return `<details class="routines" ${d.notice||d.error?"open":""}>
            <summary>Мои распорядки · ${saved.length}</summary>
            ${d.notice?`<p role="status" class="notice">${esc(d.notice)}</p>`:""}
            <p>${full?"Можно обновить сохранённый распорядок.":"Свободных мест — "+(d.planLimit-saved.length)+" из "+d.planLimit+"."} Сегодняшние отметки сохранятся.</p>
            ${saved.map(([key,items])=>`<div class="savedPlan">
                <div><strong>${esc(d.slotNames[key])}</strong><small>${esc(items.map(id=>cardById(id)?.title).filter(Boolean).join(" · "))}</small></div>
                ${btn("template_load","Выбрать","",`data-choice="${esc(key)}" aria-label="Выбрать распорядок ${esc(d.slotNames[key])}"`)}
                ${btn("template_remove",ic("bin"),"quiet",`data-choice="${esc(key)}" aria-label="Удалить распорядок ${esc(d.slotNames[key])}"`)}
            </div>`).join("")}
            ${plan.length?`<div class="savePlan"><label>Название<select id="slot">${choices(names,first)}</select></label>
                ${btn("template_save","Сохранить план","primary")}</div>`:"<p>Добавьте дела в план, чтобы его сохранить.</p>"}
            <dialog class="planConfirm" aria-labelledby="confirmPlan"><h2 id="confirmPlan"></h2><p></p>
              <div class="buttons">${btn("cancel","Отмена")}${btn("commit_plan","","primary")}</div></dialog>
        </details>`
    }
    function day(){
        const list=cards.filter(c=>!plan.includes(c)&&!c.duplicate)
        return `<section class="page"><div class="line"><h1>Мой день</h1>
            <span class="badge">${ic("check")}Сегодня ${plan.length-remaining.length} из ${plan.length}</span></div>
            <p>Соберите привычный порядок дел. Завтра отметки сбросятся, а план останется.</p>
            ${schedules()}
            <div class="split"><div class="paper schedule">
            ${plan.length?btn("day_pdf",ic("print")+"Распечатать план","link printPlan"):""}
            ${plan.length?plan.map((c,i)=>`<div class="task ${d.done.includes(c.id)?"done":""}" data-index="${i}">
                ${btn("open",`<b>${d.done.includes(c.id)?ic("check"):i+1}</b><img loading="lazy" decoding="async" alt="" src="${c.image}"><span>${esc(c.title)}
                <small>${d.done.includes(c.id)?"Готово":d.resume[c.id]?"Продолжить с шага "+(1+d.resume[c.id]):count(c.count)}</small></span>`,"go",`data-choice="${esc(c.id)}"`)}
                <div class="sort">${iconBtn("earlier","up","Выше",!i)}${iconBtn("later","down","Ниже",i===plan.length-1)}${iconBtn("drop","close","Убрать из плана")}</div></div>`).join("")
                :`<div class="start"><i>${ic("sun")}</i><h2>Начнём с утра</h2><p>Заправить кровать, помыть руки, позавтракать и почистить зубы.</p>${btn("morning",ic("plus")+"Добавить утренние дела","primary")}</div>`}
            ${plan.length?(remaining.length?btn("open",ic("play")+"Открыть следующий квест","primary fill",`data-choice="${esc(remaining[0].id)}"`):`<p class="notice">Все дела на сегодня выполнены!</p>`):""}</div>
            <aside class="paper"><h2>Добавить в план</h2>${list.length?list.map(c=>btn("append",`<img loading="lazy" decoding="async" alt="" src="${c.image}">${esc(c.title)}${ic("plus")}`,"pick",`data-choice="${esc(c.id)}"`)).join(""):"<p>Все квесты уже в плане.</p>"}</aside></div></section>`
    }
    function observations(){
        const completed=d.done.map(cardById).filter(Boolean)
        if(!completed.length)return ""
        return `<div class="paper observations"><h2>Как прошли дела сегодня?</h2>
            <p>По желанию отметьте, какая поддержка понадобилась. На каждый квест сохраняется одна отметка за день.</p>
            ${completed.map(c=>`<label>${esc(c.title)}
                <select data-observation="${esc(c.id)}">${choices({"":"Без отметки",alone:"Самостоятельно",hint:"С подсказкой",together:"Вместе со взрослым"},d.notes[c.id])}</select></label>`).join("")}</div>`
    }
    function progress(){
        const numbers=Object.entries(d.records).filter(([id])=>cardById(id))
        const total=d.days.reduce((n,t)=>n+t.total,0)
        const max=Math.max(1,...d.days.map(t=>t.total))
        return `<section class="page"><h1>Прогресс</h1><p>Последние 7 дней в этом аккаунте. Каждое завершение учитывается отдельно.</p>
            <div class="split"><div class="paper"><h2>Завершено квестов · ${total}</h2><div class="chart">
            ${d.days.map(t=>`<div><b>${t.total}</b><i style="height:${Math.max(3,120*t.total/max)}px"></i>${t.label}<small>${t.day}</small></div>`).join("")}</div></div>
            <aside class="paper info"><i>${ic("heart")}</i><h2>В своём темпе</h2>
            <p>Возврат к шагу или просьба о помощи подскажут, где попробовать знакомое фото или более короткую фразу.</p></aside></div>
            ${observations()}
            ${d.timeline?`<section class="paper"><h2>Подробности шагов</h2>
              <p>Завершено по событиям за неделю — ${d.timeline.total}. Отметьте поддержку по наблюдениям взрослого.</p>
              ${d.timeline.steps.map(s=>`<label>${esc(cardById(s.uid)?.title)} · Шаг ${s.step} · Помощь ${s.help} · ${s.count?Math.round(s.seconds/s.count)+" с в среднем":"не завершён"}
                <select data-support-step="${s.step}" data-choice="${esc(s.uid)}">${choices({"":"Без отметки",alone:"Самостоятельно",hint:"С подсказкой",together:"Вместе со взрослым"},s.support)}</select></label>`).join("")}</section>`:""}
            <h2>По квестам</h2>${numbers.length?`<div class="paper report"><div><span>Квест</span><span>Готово</span><span>Назад</span><span>Помощь</span></div>
            ${numbers.map(([id,n])=>`<div>${btn("open",esc(cardById(id).title),"link",`data-choice="${esc(id)}"`)}<b>${n.complete}</b><b>${n.back}</b><b>${n.help}</b></div>`).join("")}</div>
            <p class="note">«Назад» и «Помощь» показывают число нажатий. По этим данным нельзя судить, выполнил ли ребёнок действие самостоятельно.</p>`:
            `<p class="empty">Здесь появятся завершённые квесты, возвраты и просьбы о помощи.</p>`}</section>`
    }
    function create(){
        return `${top}<section class="paper narrow"><h1>Новый квест</h1><p>Какое дело разложим на шаги?</p>${title}
            <div class="chips">${chips.map(x=>btn("chip",x)).join("")}</div>
            <label>Где всё происходит<select id="room" ${d.online?"":"disabled"}>${choices({"":d.online?"По задаче":"В готовой серии",bath:"В ванной",kitchen:"На кухне",room:"В спальне",hall:"В прихожей"},d.room)}</select></label>
            <label>Знакомые детали <span>· необязательно</span><input id="details" maxlength="240" value="${esc(d.details)}" placeholder="Например, синяя щётка, мятная плитка"></label>
            <p class="note">${d.online?"ИИ предложит 5–8 шагов. "+(d.drawing?"Проверьте каждый кадр.":"Картинки для нового дела снимете сами, приложение подскажет шаг за шагом.")+" Текст может передаваться сервисам генерации.":"Без ключа ИИ выберите готовую задачу или введите шаги вручную. Для чистки зубов можно указать цвет щётки. Обстановка задаётся при генерации ИИ."} Не указывайте личные данные.</p>
            ${errors}<div class="buttons">${btn("create",d.error?"Повторить":"Составить шаги","primary")}${btn("manual","Ввести вручную")}</div></section>`
    }
    function loading(){
        if(d.checking)return `${top}<section class="narrow paper center" role="status"><h1>Проверяем видео</h1><p>Просматриваем кадры на сервере NeuroStep. Звук не сохраняется.</p></section>`
        const n = d.total - d.pending
        return `${top}<section class="narrow paper center" aria-live="polite">
            <h1>${d.planning?"Составляем план":"Готовим картинки"}</h1>
            <p>${d.planning?"Разбиваем задачу на простые шаги":`Готово ${n} из ${d.total}`}</p>
            ${!d.planning?`<progress value="${n}" max="${d.total}"></progress>`:""}
            <div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></section>`
    }

    function list(){
        return rows.map((s,i)=>`<article data-index="${i}">
            <div class="thumbnail">${s.image?btn("inspect",`<img loading="lazy" decoding="async" src="${s.image}" alt="${esc(s.text)}">${ic(s.clip?"play":"search")}`,"enlarge",attr("Увеличить шаг "+(i+1))):ic("photo")}</div>
            <div class="fields"><label>Шаг ${i+1}<input maxlength="85" value="${esc(s.text)}" placeholder="Напишите одно действие"></label>
            ${s.missing?'<strong class="warn">Нужна картинка</strong>':""}
            <div class="buttons">${btn("upload",ic("photo")+"Своё фото","link")}
            ${s.ownPhoto&&d.canPersonalize?btn("ref_from_step","Фон для остальных шагов","link"):""}
            ${btn("clip",ic("film")+(s.clip?"Заменить видео":"GIF / видео"),"link",attr("До 6 секунд и 12 МБ, без звука"))}
            ${s.clip?btn("still","Оставить кадр","link"):""}
            ${d.saved && (s.personal||s.history||s.clip)?btn("ask_forget",ic("bin")+"Удалить фото и версии","danger"):""}
            ${s.history?btn("undo_frame",ic("back")+"Вернуть прежнюю версию","link"):""}
            ${s.replay&&d.drawing?btn("replay_frame","Повторить с тем же seed","link"):""}
            ${s.personal?btn("restore",ic("repeat")+"Вернуть карточку","link"):d.drawing?btn("redraw",ic("repeat")+(s.retry?"Повторить":"Перерисовать"),"link"):""}</div></div>
            <div class="sort">${iconBtn("up","up","Выше",i===0)}${iconBtn("down","down","Ниже",i===rows.length-1)}
            ${iconBtn("remove","bin","Убрать шаг",rows.length<=1)}</div></article>`).join("")
    }
    function inspectStep(i){
        const dialog=q(".inspect")
        const s=rows[i]
        dialog.dataset.index=i
        dialog.querySelector("h2").textContent=`Шаг ${i+1} из ${rows.length}`
        dialog.querySelector("img").src=s.image
        dialog.querySelector(".movieSlot").innerHTML=s.clip?clipButton():""
        dialog.onclose=()=>{
            dialog.querySelector("img").removeAttribute("src")
            dialog.querySelector(".movieSlot").innerHTML=""
        }
        dialog.querySelector("p").textContent=s.text
        dialog.querySelector("[data-action=prevPic]").disabled=!rows[i-1]?.image
        dialog.querySelector("[data-action=nextPic]").disabled=!rows[i+1]?.image
        if(!dialog.open)dialog.showModal()
    }
    function preview(){
        const stats=d.stats
        const help=Object.keys(stats).filter(k=>k.startsWith("help_")).sort((a,b)=>stats[b]-stats[a])[0]
        const most=Object.keys(stats).filter(k=>k.startsWith("back_")).sort((a,b)=>stats[b]-stats[a])[0]
        return `${top}<section class="editor"><div class="line editHead"><h1>${esc(d.title)}</h1>${d.canPersonalize?btn("ref_start",ic("camera")+"По фото дома","referenceLink"):""}</div>
            <div class="guideSlot"></div>
            <p>Нажмите на кадр, чтобы увеличить. Для каждого шага подойдёт фото или видео до 6 секунд и 12 МБ.</p>
            ${d.notice?`<p class="notice" role="status">${esc(d.notice)}</p>`:""}${errors}
            <small class="draftStatus" role="status"></small><div class="mediaStatus" role="status"></div><div class="split"><div id="listArea"><div id="list">${list()}</div>
            <div class="buttons space">${btn("add",ic("plus")+"Добавить шаг","",rows.length>=8?"disabled":"")}
            ${d.saved?btn("duplicate",ic("plus")+"Сделать копию","quiet"):""}
            ${d.saved?btn("delete",ic("bin")+"Удалить квест","danger"):""}</div>
            ${d.saved?`<p class="note">Завершено раз — ${Number(stats.complete||0)}${most?` · Чаще возвращаются с шага ${Number(most.slice(5))}`:""}${help?` · Чаще просят помощи на шаге ${Number(help.slice(5))}`:""}</p>`:""}</div>
            <aside class="paper setup">${title}${d.hasSymbols?format(d.symbols):""}${voice(d.voiceMode)}${soundTest(d.voiceMode)}
            ${d.dental?brush(d.color,d.modelTeeth)+`<small>Цвет изменится во всей готовой серии. Ваши фото и видео сохранятся.</small>`:""}
            <div class="safe">${ic("shield")}<span>Проверьте кадры на лица и отражения</span></div>
            ${d.review?toggle("review","Все кадры и видео проверены. Лиц нет, ребёнку подходит.",false):
                `<small>Снимайте знакомые предметы и руки. Видео будет без звука.</small>`}
            <div class="actions"></div>
            <details class="exportBox"><summary>${ic("download")}Занятие без интернета</summary>
            <small>HTML-файл откроется в браузере без сервера. В нём видны фото и видео квеста. Храните файл у себя. История не записывается. Звук доступен по кнопке с русским голосом устройства.</small>
            ${btn("portable","Скачать плеер","fill")}</details></aside></div>
            <dialog><h2>Удалить квест?</h2><p>Он исчезнет из библиотеки и плана дня.</p><div class="buttons">${btn("cancel","Отмена")}${btn("confirm","Удалить","danger")}</div></dialog>
            <dialog class="forget" aria-labelledby="forgetTitle"><h2 id="forgetTitle">Удалить фото шага?</h2>
            <p>Фото, видео и прежние версии этого шага исчезнут без возможности восстановления. В других квестах копии останутся. Резервные копии хранятся до 28 дней.</p>
            <div class="buttons">${btn("cancel","Отмена")}${btn("forget_photo","Удалить из шага","danger")}</div></dialog>
            <dialog class="inspect"><div class="line"><h2></h2>${iconBtn("cancel","close","Закрыть")}</div>
            <img alt=""><div class="movieSlot"></div><p></p><div class="line">${btn("prevPic",ic("back")+"Назад")}${btn("nextPic","Дальше"+ic("go"),"primary")}</div></dialog></section>`
    }
    function actions(){
        const ready=rows.every(s=>s.image&&!s.missing)
        const resume=d.resuming&&d.rows.map(r=>r.id).join()===rows.map(r=>r.id).join()?d.resuming:0
        const empty=rows.filter(s=>s.missing).length
        const next=rows.findIndex(s=>s.missing)
        // Retrying cannot help while generation is off. Lead the adult through their own photos.
        const own=!d.drawing&&empty&&rows.every(s=>s.image)
        q(".guideSlot").innerHTML=own?`<div class="photoGuide paper"><strong role="status">Готово ${rows.length-empty} из ${rows.length}</strong>
            <progress value="${rows.length-empty}" max="${rows.length}" aria-label="Шаги с картинками"></progress>
            <p>Снимите шаг ${next+1}. «${esc(rows[next].text)}»</p>
            ${btn("next_photo",ic("camera")+"Добавить фото","primary fill")}
            <small>Покажите предмет и руки, без лица.</small></div>`:""
        q(".actions").innerHTML=own?"":ready?
            btn("play",ic("play")+(resume?"Продолжить с шага "+(resume+1):"Начать квест"),"primary fill",resume?'data-resume="1"':"")+
            (resume?btn("play","Начать сначала","quiet fill"):"")+
            `<div class="buttons">${btn("save","Сохранить")}${btn("print",ic("print")+"PDF","",attr("Скачать PDF"))}</div>`:
            btn("prepare",d.error||rows.some(s=>s.missing)?"Повторить":"Подготовить картинки","primary fill")
        q('.exportBox').hidden=!ready
        q('[data-action=add]').disabled=rows.length>=8
    }
    function segments(pos){
        return Array.from({length:d.total},(_,i)=>`<i class="${i===pos?"current":i<pos?"done":""}"></i>`).join("")
    }
    function safety(){
        return top+'<section class="pause center"><h1>Позови взрослого</h1><p>Для этого дела нужна помощь взрослого. Выберите другую задачу.</p></section>'
    }
    function player(){
        if(d.paused)return `<section class="pause center"><i>${ic(d.paused==="help"?"help":"pause")}</i>
            <h1>${d.paused==="help"?"Позови взрослого":"Пауза"}</h1>
            <p>${d.paused==="help"?"Покажи этот экран взрослому рядом.":"Можно отдохнуть."}</p>
            ${d.paused==="help"?`<img class="helpFrame" src="${d.image}" alt="${esc(d.text)}"><h2>${esc(d.text)}</h2>
            ${d.voiceMode==="off"?"":btn("voice",ic("sound")+"Слушать","listen")}<div class="voiceStatus" role="status"></div>`:""}
            ${btn("continue",ic("play")+"Продолжить","primary")}${d.offline?"":btn("edit","Родителю","quiet")}</section>`
        const dots=segments(d.index)
        return `<section class="player center"><header>${d.offline?"<span></span>":btn("edit",ic("back")+"Родителю","quiet")}
            <strong>Шаг ${d.index+1} из ${d.total}</strong>${btn("pause",ic("pause")+"Пауза","quiet")}</header>
            <div class="dots" aria-hidden="true">${dots}</div>
            <img class="scene" alt="${esc(d.text)}" src="${d.image}">
            ${d.clip?clipButton():""}<h1 aria-live="polite">${esc(d.text)}</h1>${errors}
            ${prefs.next&&d.after?`<p class="after">Дальше · ${esc(d.after)}</p>`:""}
            <div class="controls">${d.voiceMode==="off"?"":btn("voice",ic("sound")+"Слушать","listen")}
            ${btn("next",ic("check")+"Готово","primary next")}</div>
            <div role="status" class="voiceStatus"></div>
            <div class="under">${d.index?btn("previous",ic("back")+"Назад","quiet"):""}${btn("help",ic("help")+"Нужна помощь","quiet")}</div></section>`
    }
    function finale(){
        const reward=prefs.reward==="plain"?"":prefs.reward==="check"?
            `<div class="award">${ic("check")}</div>`:'<img src="app/static/win.svg" alt="Звезда">'
        return `<section class="center narrow finale">${reward}
            <h1 role="status">Квест завершён!</h1>
            ${prefs.reward==="plain"?"":`<div class="dots" aria-hidden="true">${segments(d.total)}</div>`}
            <p>Все шаги выполнены.</p>
            <div class="buttons">${btn("again",ic("repeat")+"Ещё раз","primary")}${d.offline?"":btn("home",ic("home")+"На главную")}</div></section>`
    }
    let sent=false
    const send = (action, info={})=>{
        if(sent)return
        if(action==="home")root.flushDraft?.()
        clearTimeout(root.saveTimer)
        sent=true
        if(action!=="tick" && action!=="voice")root.inert=true
        setTriggerValue("action",{revision:d.revision, action, ...info})
    }
    const err = message=>{
        q(".error").hidden=false
        q(".error").textContent=message
        q(".error").scrollIntoView({block:"center"})
    }
    function say(){
        const status = q(".voiceStatus")
        const fail = ()=>{if(status && root.last===pageId) status.innerHTML="Озвучка недоступна. "+btn("voice","Повторить","link")}
        const local=()=>speakLocal(d.text,fail)
        if(d.sound){
            root.audio?.pause()
            root.audio=new Audio("data:audio/mpeg;base64,"+d.sound)
            root.audio.volume=(prefs.volume??75)/100
            root.audio.playbackRate=(prefs.speed??90)/100
            root.audio.onplaying=()=>parentElement.playback?.(d.revision)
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
    root.inert=false
    root.className=(prefs.calm?"calm ":"")+(prefs.large?"large ":"")+d.screen+"Page"
    const pageId=d.screen+(d.phase||"")+(d.screen==="player"?d.index+d.paused:d.screen==="home"?tab:"")
    if(d.screen!=="player")root.played=null
    const samePlayer=pageId===root.last && d.screen==="player" && q(".scene")
    if(d.screen==="preview" && d.saved && root.filter==="ready")root.filter="all"
    if(!samePlayer){
        root.innerHTML=({home,reference,create,preview,loading,player,finale,safety}[d.screen]||(()=>errors+back))()
        if(d.screen!=="reference"||d.phase!=="render")delete root.scalingName
        if(q("#pointTarget"))showPoint()
        if(q(".grid"))updateGrid()
        if(d.screen==="preview")actions()
        if(d.portable){
            const bytes=Uint8Array.from(atob(d.portable),x=>x.charCodeAt(0))
            const link=document.createElement("a")
            link.href=URL.createObjectURL(new Blob([bytes],{type:"text/html;charset=utf-8"}))
            link.download="NeuroStep.html"
            link.click()
            setTimeout(()=>URL.revokeObjectURL(link.href),30000)
        }
        if(d.pdf){
            const a=document.createElement("a")
            a.href="data:application/pdf;base64,"+d.pdf
            a.download="NeuroStep.pdf"
            a.click()
        }
        if(pageId!==root.last || d.error){
            const heading=q("h1")
            if(heading && root.last && d.screen!=="loading"){
                heading.tabIndex=-1
                heading.focus({preventScroll:true})
            }
            root.scrollIntoView({block:"start"})
            if(d.error)q(".error")?.scrollIntoView({block:"center"})
        }
        root.last=pageId
    }
    if(d.screen==="player"&&!d.paused)updateVoice()
    if(d.paused==="help" && d.enabled && (d.waiting || d.sound!==undefined))updateVoice()
    clearTimeout(root.timer)
    if(d.waiting || d.screen==="loading" || ["render","analysis","unpack","generate"].includes(d.phase))root.timer=setTimeout(()=>send("tick"),d.phase==="render"?200:d.phase==="generate"?1000:400)

    root.flushDraft=null
    const autosave=()=>{
        if(d.screen!=="preview"||sent)return
        const payload={title:q("#title").value,revision:d.revision,rows:rows.map(({id,text})=>({id,text}))}
        const status=q(".draftStatus")
        status.textContent="Сохраняем черновик…"
        clearTimeout(root.saveTimer)
        root.flushDraft=()=>{
            clearTimeout(root.saveTimer)
            root.flushDraft=null
            parentElement.saveDraft?.(payload).then(()=>{
                status.textContent="Черновик сохранён"
            }).catch(()=>{status.textContent="Не удалось сохранить черновик. Проверьте связь."})
        }
        root.saveTimer=setTimeout(root.flushDraft,350)
    }
    root.oninput = ev=>{
        if(ev.target.type==="search"){
            root.term=ev.target.value
            return updateGrid()
        }
        const card=ev.target.closest("#list article")
        if(ev.target.id==="title" && d.screen==="preview")autosave()
        if(card){
            const step=rows[+card.dataset.index]
            step.text=ev.target.value
            autosave()
            step.retry=false
            if(step.personal){
                const review=q("#review")
                if(review)review.checked=false
                return
            }
            step.image=""
            card.querySelector(".thumbnail").innerHTML=ic("photo")
            actions()
        }
    }
    root.onchange = e=>{
        if(e.target.id==="voice"){
            stopSpeech()
            q(".soundTest").hidden=e.target.value==="off"
            return
        }
        if(e.target.id==="preset")return send("ref_select",{preset:e.target.value})
        if(e.target.id==="pointTarget")return showPoint()
        if(e.target.id==="detailed")q("#consent").checked=false
        if(e.target.name==="method"){
            if(q("#remote"))q("#remote").hidden=e.target.value!=="cloud"
            if(q(".faucetEdit"))q(".faucetEdit").hidden=e.target.value==="cloud"
            if(q("#consent"))q("#consent").checked=false
            return
        }
        if(e.target.type==="color")e.target.closest("[data-layer]").querySelector("button").click()
        if(e.target.dataset.observation)return send("support",{choice:e.target.dataset.observation,support:e.target.value,tab})
        if(d.screen==="preview" && e.target.matches("[name=format]")){
            send("format",{title:q("#title").value,voice:q("#voice").value,
                rows:rows.map(({id,text})=>({id,text})),symbols:e.target.value==="symbols"})
        }
        if(d.screen==="preview" && e.target.matches("[name=color],#model")){
            send("brush",{title:q("#title").value,voice:q("#voice").value,
                rows:rows.map(({id,text})=>({id,text})),color:q("[name=color]:checked").value,model:q("#model")?.checked??d.modelTeeth})
        }
    }
    let pressed
    const gateTarget=el=>["player","finale"].includes(d.screen) && d.pin && el.closest("[data-action=edit],[data-action=home]")
    root.onpointerdown=ev=>{pressed=gateTarget(ev.target)?performance.now():null}
    root.onkeydown=ev=>{
        if(gateTarget(ev.target) && !ev.repeat && ["Enter"," "].includes(ev.key))pressed=performance.now()
        if(d.screen==="create" && ev.key==="Enter" && ev.target.matches("input")){
            ev.preventDefault()
            q("[data-action=create]").click()
        }
    }
    root.onclick = ev=>{
        if(gateTarget(ev.target) && (pressed==null || performance.now()-pressed<900)){
            const button=gateTarget(ev.target)
            button.setAttribute("aria-label","Удерживайте одну секунду")
            button.textContent="Удержите 1 с"
            return
        }
        if(ev.target.id==="tapPhoto"){
            const box=ev.target.getBoundingClientRect()
            const x=Math.round((ev.clientX-box.left)*1024/box.width)
            const y=Math.round((ev.clientY-box.top)*1024/box.height)
            return setPoint([x,y])
        }
        if(ev.target.id==="swatchPhoto")return pixel(ev)
        const el=ev.target.closest("[data-action]")
        if(!el)return
        const a=el.dataset.action
        if(["play","ref_play"].includes(a) && !d.offline && document.fullscreenEnabled && !document.fullscreenElement && !root.dataset.noFullscreen){
            document.documentElement.requestFullscreen().catch(()=>{})
        }
        if(a==="soundcheck"){
            const status=q(".soundTest [role=status]")
            status.textContent="Проверка звука…"
            return speakLocal("Первый шаг.",()=>{
                status.textContent="Русский голос устройства недоступен. Выберите «Без звука» или установите голос на устройстве."
            },()=>{status.textContent="Если вы слышите «Первый шаг», звук готов."})
        }
        if(d.screen!=="player"&&root.narration)stopSpeech()
        if(a==="guide")return q(".guide").showModal()
        if(a==="zoom")return zoomRef(Number(el.dataset.at))
        if(a==="zoomPrev"||a==="zoomNext")return zoomRef(Number(q(".proofZoom").dataset.at)+(a==="zoomNext"?1:-1))
        if(a==="ref_upload")return pickPhoto()
        if(a==="ref_example"||a==="ref_prepared")return send(a,{preset:el.dataset.preset})
        if(a==="ref_camera")return pickPhoto(true)
        if(a==="ref_scale"){
            const percent=Number(el.dataset.percent)
            if(percent===d.actionScale)return
            root.scalingName=q("#copyName")?.value
            return send(a,{percent})
        }
        if(a==="clearFaucet")return setPoint(null)
        if(a==="layer"){
            for(const p of root.querySelectorAll("[data-layer]")){
                const selected=p.contains(el)
                p.classList.toggle("picked",selected)
                p.querySelector("button").setAttribute("aria-pressed",selected)
            }
            return
        }
        if(a==="ref_generate"||a==="ref_retry"){
            const mode=q("[name=method]:checked")?.value||(d.modes.includes(d.mode)?d.mode:d.modes[0])
            const consent=!!q("#consent")?.checked
            if(mode==="cloud"&&!consent)return err("Для отправки фото подтвердите отдельное согласие.")
            const colors=Object.fromEntries(Object.keys(layers).map(key=>[key,q('[data-layer="'+key+'"] input')?.value||d.colors[key]]))
            const detailed=mode==="cloud"&&!!q("#detailed")?.checked
            return send(a,{colors,consent,mode,detailed,teachingModel:q("#teachingModel")?.checked,...(mode!=="cloud"?edits:{})})
        }
        if(a==="ref_commit"||a==="ref_play"){
            if(!q("#confirmPhotos").checked)return err("Проверьте серию и отметьте подтверждение перед сохранением.")
            return send("ref_commit",{name:q("#copyName").value,review:true,launch:a==="ref_play"})
        }
        if(a==="loop")return toggleLoop(el,el.getAttribute("aria-pressed")!=="true")
        if(a==="options"){
            q(".settings").onclose=stopSpeech
            return q(".settings").showModal()
        }
        if(a==="cancel")return el.closest("dialog").close()
        if(a==="inspect")return inspectStep(Number(el.closest("article").dataset.index))
        if(a==="prevPic"||a==="nextPic")return inspectStep(Number(q(".inspect").dataset.index)+(a==="nextPic"?1:-1))
        if(a==="settings"){
            const prefs={notify:q("#notify").checked,volume:Number(q("#volume").value),speed:Number(q("#speed").value),voice:q("#voice").value,reward:q("#reward").value,symbols:q("[name=format]:checked").value==="symbols",calm:q("#calm").checked,large:q("#large").checked,
                next:q("#after").checked,color:q("[name=color]:checked").value,model:q("#model").checked}
            return send(a,{tab,prefs})
        }
        if(a==="filter"){
            root.filter=el.dataset.filter
            return updateGrid()
        }
        if(["template_load","template_save","template_remove"].includes(a)){
            const choice=el.dataset.choice||q("#slot").value
            if((a==="template_save" && !d.templates[choice]) || (a==="template_load" && !plan.length))
                return send(a,{tab,choice})
            const dialog=q(".planConfirm")
            const word={template_load:"Выбрать",template_save:"Заменить",template_remove:"Удалить"}[a]
            dialog.querySelector("h2").textContent=word+" «"+d.slotNames[choice]+"»?"
            dialog.querySelector("p").textContent={template_save:"В этом распорядке останутся только дела из плана на сегодня.",
                template_load:"План на сегодня изменится. Отметки о выполнении останутся.",
                template_remove:"План на сегодня и сами квесты останутся."}[a]
            const commit=dialog.querySelector("[data-action=commit_plan]")
            commit.textContent=word
            commit.dataset.op=a
            commit.dataset.choice=choice
            return dialog.showModal()
        }
        if(a==="commit_plan"){
            q(".planConfirm").close()
            return send(el.dataset.op,{tab,choice:el.dataset.choice})
        }
        if(["morning","drop","earlier","later","append"].includes(a)){
            const ids=plan.map(c=>c.id)
            const at=Number(el.closest(".task")?.dataset.index)
            if(a==="append")ids.push(el.dataset.choice)
            if(a==="morning")for(const name of ["Заправить кровать","Помыть руки","Позавтракать","Почистить зубы"]){
                const c=cards.find(c=>c.title===name)
                if(c)ids.push(c.id)
            }
            if(a==="drop")ids.splice(at,1)
            if(a==="earlier"||a==="later")ids.splice(at+(a==="earlier"?-1:1),0,ids.splice(at,1)[0])
            return send("plan",{tab,plan:ids})
        }
        if(a==="chip"){
            q("#title").value=el.textContent
            q("#title").focus()
            return
        }
        if(a==="voice" && d.waiting)return
        if(a==="voice" && (d.sound || !d.enabled || !navigator.onLine)){
            q(".voiceStatus").textContent=""
            return say()
        }
        if(d.screen==="player" && a!=="voice"){
            if(q(".movie[aria-pressed=true]"))toggleLoop(q(".movie"),false)
            root.audio?.pause()
            stopSpeech()
        }
        const payload={title:q("#title")?.value, details:q("#details")?.value,
            choice:el.dataset.choice, index:d.index, room:q('#room')?.value, tab:el.dataset.tab||(d.screen==='finale'&&tab!=='day'?'home':tab)}
        if(d.screen!=="preview"||a==="home")return send(a,payload)
        const i=Number(el.closest("article")?.dataset.index)
        if((a==="ref_from_step"||a==="ref_start")&&q("#review")&&!q("#review").checked){
            q("#review").focus()
            return err("Сначала проверьте загруженные кадры и отметьте подтверждение в редакторе.")
        }
        if(a==="ask_forget"){
            const box=q(".forget")
            box.dataset.step=rows[i].id
            box.querySelector("h2").textContent="Удалить фото шага "+(i+1)+"?"
            return box.showModal()
        }
        if(a==="forget_photo"){
            const box=el.closest("dialog")
            box.close()
            return send(a,{title:q("#title").value,confirm:true,step_id:box.dataset.step,
                rows:rows.map(({id,text})=>({id,text}))})
        }
        if(a==="delete")return q("dialog").showModal()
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
            autosave()
            actions()
            q(`[data-index="${Math.min(target,rows.length-1)}"] input`)?.focus()
            return
        }
        Object.assign(payload,{voice:q("#voice").value,review:!!q("#review")?.checked,resume:!!el.dataset.resume,index:i,
            rows:rows.map(({id,text})=>({id,text}))})
        if(a==="clip"){
            const input=document.createElement("input")
            input.type="file"
            input.accept="image/gif,video/mp4,video/webm,video/quicktime"
            input.onchange=async()=>{
                const file=input.files[0]
                if(!file)return
                const status=q(".mediaStatus")
                try{
                    if(file.size>12000000)throw Error()
                    status.textContent="Подготавливаем видео без звука…"
                    root.inert=true
                    const media=await sampleVideo(file)
                    send("clip",{...payload,media})
                }catch{
                    root.inert=false
                    status.textContent=""
                    err("Выберите GIF или поддерживаемое браузером видео от 0,25 до 6 секунд и до 12 МБ.")
                }
            }
            openPicker(input)
        }else if(a==="next_photo"){
            pickPhoto(false,{...payload,index:rows.findIndex(s=>s.missing)})
        }else if(a==="upload"){
            pickPhoto(false,payload)
        }else send(a,payload)
    }
}
