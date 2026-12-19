// This session exists only inside the downloaded file.
const routine=JSON.parse(document.getElementById("routine").textContent)
let index=0, paused=""
function present(){
    const current=routine.steps[index]
    const data={
        ...current,screen:current?"player":"finale",total:routine.steps.length,
        index,paused,offline:true,after:routine.steps[index+1]?.text||"",prefs:routine.prefs,
        enabled:false,auto:false,voiceMode:routine.voice?"button":"off"
    }
    neurostep({parentElement:document.body,data,setTriggerValue:(_,event)=>{
        switch(event.action){
            case "next": index++; break
            case "previous": index=Math.max(0,index-1); break
            case "help": case "pause": paused=event.action; break
            case "continue": paused=""; break
            case "again": index=0; paused=""; break
        }
        present()
    }})
}
present()
