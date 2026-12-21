const assert=require("node:assert/strict");
const path=require("node:path");
const preview=process.env.SAVIA_PREVIEW_FOLDER;
const {chromium}=require(process.env.SAVIA_PLAYWRIGHT_MODULE);
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.SAVIA_BROWSER_EXECUTABLE || undefined,headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    const errors=[];
    page.on("pageerror",error=>errors.push(String(error)));
    await page.goto("http://127.0.0.1:4011/");
    await page.getByLabel("Correo institucional").fill("student@example.test");
    await page.getByLabel("Contraseña",{exact:true}).fill("FixturePass!2026");
    await page.getByRole("button",{name:"Iniciar sesión"}).click();
    await page.getByRole("heading",{name:"Hola, student"}).waitFor();
    assert.equal(await page.getByRole("heading",{name:"Próximas actividades"}).count(),0);
    const visit=async(name,heading)=>{
      await page.locator("#navigation").getByRole("button",{name,exact:true}).click();
      await page.getByRole("heading",{name:heading,exact:true}).waitFor();
      assert.equal(await page.evaluate(()=>document.activeElement.tagName),"H1");
    };
    await visit("Evaluaciones","Evaluaciones");
    await page.getByRole("button",{name:"Abrir evaluación"}).click();
    await page.getByRole("heading",{name:"Evaluación de prueba"}).waitFor();
    await page.getByText("1 / 1",{exact:true}).waitFor();
    await visit("Biblioteca","Biblioteca");
    await page.getByRole("heading",{name:"Recurso de prueba"}).waitFor();
    if(preview) await page.screenshot({path:path.join(preview,"savia-biblioteca-prueba.png"),fullPage:true});
    await page.getByLabel("Buscar por título, tema o curso").fill("Lectura real");
    await page.getByRole("heading",{name:"Lectura real"}).waitFor();
    assert.equal(await page.getByRole("heading",{name:"Recurso de prueba"}).count(),0);
    await visit("Tutorías","Tutorías");
    await page.getByRole("heading",{name:"Tutoría de prueba"}).waitFor();
    await visit("Foros","Foros");
    await page.getByRole("button",{name:"Abrir conversación"}).click();
    await page.getByRole("heading",{name:"Foro de prueba"}).waitFor();
    assert.equal(await page.getByText("Respuesta de prueba",{exact:true}).count(),0);
    await visit("Asistencia","Asistencia");
    await page.getByText("JUSTIFICADA",{exact:true}).waitFor();
    await visit("Soporte","Soporte");
    await page.getByRole("button",{name:"Ver solicitud"}).click();
    await page.getByRole("heading",{name:"Prueba de soporte"}).waitFor();
    await page.getByText("Respuesta de prueba",{exact:true}).waitFor();
    await visit("Mensajes","Mensajes");
    await page.getByText("Mensaje privado de prueba",{exact:true}).waitFor();
    await page.getByRole("button",{name:"Marcar como leído"}).click();
    await page.getByText("Leído",{exact:true}).waitFor();
    await visit("Perfil","Mi perfil");
    const checkbox=page.getByLabel("Mostrar próximas actividades en Inicio");
    assert.equal(await checkbox.isChecked(),false);
    await checkbox.check();
    await page.getByRole("button",{name:"Guardar preferencias"}).click();
    await page.getByText("Preferencias guardadas.").waitFor();
    await visit("Inicio","Hola, student");
    await page.getByRole("heading",{name:"Próximas actividades"}).waitFor();
    await visit("Cursos","Mis cursos");
    await page.getByRole("button",{name:/Abrir asignatura/}).first().click();
    const tab=page.getByRole("tab",{name:"Contenido"});
    await tab.waitFor();await tab.focus();await tab.press("ArrowRight");
    const activities=page.getByRole("tab",{name:"Actividades"});
    assert.equal(await activities.getAttribute("aria-selected"),"true");
    assert.equal(await activities.evaluate(el=>el===document.activeElement),true);
    assert.equal(await page.getByRole("tabpanel").count(),1);
    await page.setViewportSize({width:360,height:780});
    await page.getByRole("button",{name:"Abrir menú"}).click();
    await page.keyboard.press("Escape");
    assert.equal(await page.getByRole("button",{name:"Abrir menú"}).getAttribute("aria-expanded"),"false");
    assert.equal(await page.getByRole("button",{name:"Abrir menú"}).evaluate(el=>el===document.activeElement),true);
    const fits=await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth);
    assert.equal(fits,true);
    // Recorrer las secciones en teléfono, incluyendo el menú táctil.
    for(const size of [{width:360,height:780},{width:390,height:844}]){
      await page.setViewportSize(size);
      for(const [name,title] of [["Inicio","Hola, student"],["Cursos","Mis cursos"],["Calificaciones","Calificaciones"],["Evaluaciones","Evaluaciones"],["Calendario","Calendario"],["Avisos","Avisos"],["Biblioteca","Biblioteca"],["Tutorías","Tutorías"],["Foros","Foros"],["Mensajes","Mensajes"],["Asistencia","Asistencia"],["Soporte","Soporte"],["Perfil","Mi perfil"],["Ayuda","Ayuda"]]){
        await page.getByRole("button",{name:"Abrir menú"}).click();
        await page.locator("#navigation").getByRole("button",{name,exact:true}).click();
        await page.getByRole("heading",{name:title,exact:true}).waitFor();
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,name+" "+size.width);
        if(preview && name==="Biblioteca" && size.width===390)await page.screenshot({path:path.join(preview,"savia-movil.png"),fullPage:true});
      }
    }

    for(const [actor,pageName,headingName] of [["TEACHER","Evaluaciones","Evaluaciones"],["ADMIN","Administración","Administración"],["SUPER","Seguridad","Seguridad"]]){
      const privileged=await browser.newContext({viewport:{width:1280,height:850}});
      const tab=await privileged.newPage();
      tab.on("pageerror",error=>errors.push(String(error)));
      await privileged.addCookies([{name:"savia_sid",value:process.env["SAVIA_FIXTURE_"+actor],url:"http://127.0.0.1:4011/"}]);
      await tab.goto("http://127.0.0.1:4011/");
      await tab.locator("#navigation").getByRole("button",{name:pageName,exact:true}).click();
      await tab.getByRole("heading",{name:headingName,exact:true}).waitFor();
      if(actor==="TEACHER"){
        await tab.getByRole("button",{name:"Consultar banco de preguntas"}).click();
        await tab.getByRole("button",{name:"Reutilizar pregunta"}).waitFor();
        await tab.getByRole("button",{name:"Reutilizar pregunta"}).click();
        assert.equal(await tab.getByText("Pregunta 2",{exact:true}).count(),1);
      }else if(actor==="ADMIN"){
        await tab.getByRole("heading",{name:"Gestión académica"}).waitFor();
        await tab.locator("tr").filter({hasText:"TEST-1"}).getByRole("button",{name:"Editar materia"}).click();
        await tab.getByRole("heading",{name:"Gestionar Curso de prueba"}).waitFor();
        assert.equal(await tab.getByLabel("Nombre de la materia").inputValue(),"Curso de prueba");
        await tab.getByRole("button",{name:"Volver a administración"}).click();
        await tab.getByRole("heading",{name:"Importar matrículas"}).waitFor();
        if(preview)await tab.screenshot({path:path.join(preview,"savia-administracion-verificada.png"),fullPage:true});
        await tab.getByLabel("Contenido CSV").fill("course_code,student_email\nTEST-1,outsider@example.test");
        await tab.getByRole("button",{name:"Revisar archivo"}).click();
        await tab.getByText("Ya matriculado",{exact:true}).waitFor();
        await tab.locator("#navigation").getByRole("button",{name:"Mensajes",exact:true}).click();
        await tab.getByText("Reporte ficticio",{exact:false}).waitFor();
      }else{
        await tab.getByRole("heading",{name:"Actividad reciente"}).waitFor();
        if(preview) await tab.screenshot({path:path.join(preview,"savia-seguridad-prueba.png"),fullPage:true});
        await tab.locator("#navigation").getByRole("button",{name:"Administración",exact:true}).click();
        await tab.getByRole("heading",{name:"Gestión académica"}).waitFor();
        await tab.locator("tr").filter({hasText:"TEST-1"}).getByRole("button",{name:"Editar materia"}).click();
        await tab.getByRole("heading",{name:"Gestionar Curso de prueba"}).waitFor();
        if(preview)await tab.screenshot({path:path.join(preview,"savia-superadmin-edicion.png"),fullPage:true});
      }
      await privileged.close();
    }
    assert.deepEqual(errors,[]);
    console.log("OK: navegación, filtros, historial, preferencias, teclado y pantalla móvil (360px).");
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
