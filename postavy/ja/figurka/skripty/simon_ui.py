
# ======================================================================================
#  OVLADANI V BLENDERU: panel "Simon" v postrannim panelu 3D okna (klavesa N)
# ======================================================================================
import json, unicodedata, blf
from mathutils import Matrix
from bpy.props import FloatProperty, IntProperty, BoolProperty, EnumProperty, StringProperty, PointerProperty

KOSTRA = 'Simon_kostra'
POSTAVA = 'Simon'
TISK_OBJ = 'Simon_tisk'
POZY_TEXT = 'simon_pozy.json'

PRESETY = {
    'KLICENKA': dict(vyska_mm=60.0, voxel_mm=0.12, decimace=0.35, nafouknuti_mm=0.12, uzavreni_mm=0.12, otevreni_mm=0.2, zesileni_mm=0.15, zesileni_palcu=1.0, zesileni_nohou_mm=0.25, ruce_meritko=1.0, vyhlazeni_podpazi=0,
                     ocko=True, ocko_dira_mm=4.5, ocko_tl_mm=2.5, podstavec=True, podstavec_tl_mm=2.0, podstavec_okraj_mm=1.2),
    'FIGURKA': dict(vyska_mm=150.0, voxel_mm=0.25, decimace=0.30, nafouknuti_mm=0.05, uzavreni_mm=0.15, otevreni_mm=0.25, zesileni_mm=0.15, zesileni_palcu=1.0, zesileni_nohou_mm=0.0, ruce_meritko=1.0, vyhlazeni_podpazi=0,
                    ocko=False, ocko_dira_mm=4.5, ocko_tl_mm=2.5, podstavec=True, podstavec_tl_mm=3.0, podstavec_okraj_mm=5.0),
}
# co jde v panelu menit rucne (ostatni hodnoty presetu se berou tak, jak jsou)
_V_PANELU = ('vyska_mm', 'ocko', 'ocko_dira_mm', 'podstavec', 'ruce_meritko', 'zesileni_mm', 'vyhlazeni_podpazi')


def _kostra():
    return bpy.data.objects.get(KOSTRA)


def _postava():
    return bpy.data.objects.get(POSTAVA)


def _chyba_poz():
    """Kdyz si uzivatel text s pozami rucne upravil a udelal v nem preklep, vrati popis chyby (jinak None)."""
    t = bpy.data.texts.get(POZY_TEXT)
    if t is None:
        return None
    try:
        return None if isinstance(json.loads(t.as_string()), dict) else 'Text "%s" nemá správný tvar' % POZY_TEXT
    except ValueError as e:
        return 'Text "%s" má chybu na řádku %d' % (POZY_TEXT, getattr(e, 'lineno', 1))


def nacti_pozy():
    t = bpy.data.texts.get(POZY_TEXT)
    return {} if t is None or _chyba_poz() else json.loads(t.as_string())


def uloz_pozy(pozy):
    t = bpy.data.texts.get(POZY_TEXT) or bpy.data.texts.new(POZY_TEXT)
    t.clear(); t.write(json.dumps(pozy, ensure_ascii=False, indent=1))


def nastav_pozu(arm, data):
    """data = {jmeno_kosti: {'q': [w,x,y,z], 's': [..], 'l': [..]}}; kosti, ktere chybi, se vrati do klidu.
    Klice zacinajici podtrzitkem nejsou kosti: '_tisk' je doporucene nastaveni tisku, '_usmev' (0-1) je usmev (kdyz chybi, je 0)."""
    from mathutils import Quaternion
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        d = data.get(pb.name)
        pb.rotation_quaternion = Quaternion(d['q']) if d else Quaternion()
        pb.scale = d.get('s', (1, 1, 1)) if d else (1, 1, 1)
        pb.location = d.get('l', (0, 0, 0)) if d else (0, 0, 0)
    nastav_usmev(_postava(), data.get('_usmev', 0.0))
    bpy.context.view_layer.update()


def _doporuceni(n):
    """Doporucene hodnoty tisku pro prave zvolenou pozu a typ vytisku (napr. Ruce na pasku: bez zesileni rukou, s vyhlazenim podpazi)."""
    d = nacti_pozy().get(n.aktivni_poza, {})
    return dict(d.get('_tisk', {}).get(n.typ.lower(), {}))


# co umi doporucit poza; vysku, ocko a podstavec si uzivatel nastavuje sam a kliknuti na pozu mu je nesmi vratit
_Z_POZY = ('ruce_meritko', 'zesileni_mm', 'vyhlazeni_podpazi')


def _nastav_panel(n, jen_poza=False):
    """Zmena typu vytisku nastavi cely panel podle presetu; kliknuti na pozu jen hodnoty, ktere se k poze vazou."""
    p = dict(PRESETY[n.typ]); p.update(_doporuceni(n))
    for kl in (_Z_POZY if jen_poza else _V_PANELU):
        setattr(n, kl, p[kl])


def aktualni_poza(arm):
    out = {}
    for pb in arm.pose.bones:
        if pb.rotation_mode != 'QUATERNION':
            q = pb.matrix_basis.to_quaternion()
        else:
            q = pb.rotation_quaternion
        s = pb.scale; l = pb.location
        if abs(q.w - 1) > 1e-7 or max(abs(s.x - 1), abs(s.y - 1), abs(s.z - 1)) > 1e-7 or l.length > 1e-9:
            d = {'q': [round(v, 7) for v in q]}
            if max(abs(s.x - 1), abs(s.y - 1), abs(s.z - 1)) > 1e-7: d['s'] = [round(v, 6) for v in s]
            if l.length > 1e-9: d['l'] = [round(v, 7) for v in l]
            out[pb.name] = d
    return out


def _preset_zmena(self, context):
    _nastav_panel(self)


class SIMON_Nastaveni(bpy.types.PropertyGroup):
    typ: EnumProperty(name='Typ výtisku', items=[('KLICENKA', 'Klíčenka', 'Malá figurka s očkem na klíče'), ('FIGURKA', 'Figurka', 'Větší figurka na poličku s podstavcem')], default='KLICENKA', update=_preset_zmena)
    vyska_mm: FloatProperty(name='Výška postavy (mm)', description='Výška od podrážky po temeno v klidové póze; očko a podstavec se přičítají', default=60.0, min=30.0, max=400.0)
    ocko: BoolProperty(name='Očko na klíče', default=True)
    ocko_dira_mm: FloatProperty(name='Díra očka (mm)', description='4,5 mm stačí na běžný kroužek na klíče do 25 mm, kuličkový řetízek i spojovací kroužek; pro velký 30mm kroužek dej 5', default=4.5, min=2.0, max=10.0)
    podstavec: BoolProperty(name='Podstavec', default=True)
    ruce_meritko: FloatProperty(name='Zvětšení rukou', description='1,0 = ruce jako na skenu. Větší ruce se u malé klíčenky tolik nelámou, ale vypadají nepřirozeně', default=1.0, min=1.0, max=2.0)
    zesileni_mm: FloatProperty(name='Zesílení rukou (mm)', description='O kolik se na každé straně zesílí ruce a prsty (větší hodnota = odolnější, ale tlustší prsty)', default=0.15, min=0.0, max=1.0)
    vyhlazeni_podpazi: IntProperty(name='Vyhlazení podpaží', description='Kolikrát vyhladit přechod mezi paží a trupem. Když jsou paže dole u těla, volná látka mikiny se v podpaží mačká do hřebínků a štěrbin; 25 je vyhladí, 0 nechá sken beze změny. U zvednuté paže vyhlazení samo slábne (od 40 stupňů) a nad 60 stupňů se vypne', default=0, min=0, max=60)
    aktivni_poza: StringProperty(default='')
    nazev: StringProperty(name='Název souboru', default='moje_poza')
    nazev_pozy: StringProperty(name='Název pózy', default='Moje póza')
    zprava: StringProperty(default='')


def _parametry(n):
    p = dict(PRESETY[n.typ]); p.update(_doporuceni(n))
    # cisla z panelu jsou ulozena s jednoduchou presnosti (0.15 -> 0.150000006); zaokrouhleni vrati presne cislo z presetu,
    # takze export z panelu dava stejny soubor jako davkovy skript vyrob_tisk.py
    p.update({kl: (round(h, 6) if isinstance(h, float) else h) for kl, h in ((kl, getattr(n, kl)) for kl in _V_PANELU)})
    # u jine velikosti, nez ma preset, prizpusobit rozliseni, aby soubor nebyl zbytecne velky ani hruby
    if abs(n.vyska_mm - PRESETY[n.typ]['vyska_mm']) > 1e-3:
        p['voxel_mm'] = max(0.08, min(0.35, n.vyska_mm / 500.0))
    return p


def _zprava_text(z):
    k = z['kontroly']; r = k['rozmer_mm']; t = z['tloustka_oblasti_mm']
    palce = min([t[x]['p10'] for x in ('palec_L', 'palec_P') if x in t] or [0])
    stav = 'V POŘÁDKU (vodotěsná, z jednoho kusu)' if k['v_poradku'] else 'POZOR, netiskni: ' + '; '.join(z.get('vady') or ['chyba sítě'])
    text = 'Kontrola sítě: %s | %.0f × %.0f × %.0f mm | %.1f cm³ | %d trojúhelníků' % (stav, r[0], r[1], r[2], k['objem_cm3'], k['trojuhelniku'])
    # kdyz jsou ruce schovane v kapsach nebo palce lezi na tele, namerena tloustka palcu nic nerika (paprsek projde az do tela)
    if len(z.get('ruce_zmensene_v_poze') or []) == 2: text += ' | ruce jsou v póze schované'
    elif palce > 0.03 * z['parametry']['vyska_mm'] * z['parametry']['ruce_meritko']: text += ' | palce leží na těle'
    else: text += ' | palce cca %.1f mm' % palce
    st = z.get('stabilita') or {}
    if st.get('rezerva_mm') is not None and not st.get('stoji', True):
        text += ' | POZOR: těžiště je mimo podstavu, figurka se převrátí'
    return text


def _priprav_rezim(context):
    """Tlacitka funguji i z rezimu uprav (Tab). V nem kostra ukazuje klidovou pozu a sit neni prepsana, takze by se vytiskla A-poza
    nebo by export skoncil chybou. Pose Mode zustane zapnuty, at jde dal otacet kostmi."""
    if context.mode not in ('OBJECT', 'POSE'):
        bpy.ops.object.mode_set(mode='OBJECT')


def _postav_tisk(context):
    _priprav_rezim(context)
    arm = _kostra(); ob = _postava()
    if arm is None or ob is None:
        raise RuntimeError('V souboru chybí objekt "%s" nebo "%s".' % (KOSTRA, POSTAVA))
    n = context.scene.simon
    tob, z = priprav_tisk(ob, arm, jmeno=TISK_OBJ, **_parametry(n))
    kol = bpy.data.collections.get('Tisk')
    if kol is None:
        kol = bpy.data.collections.new('Tisk'); context.scene.collection.children.link(kol)
    for c in list(tob.users_collection): c.objects.unlink(tob)
    kol.objects.link(tob)
    # vedle postavy (o sirku pozy + kousek), at je postava ve scene kdekoli
    xs = [v.co.x for v in tob.data.vertices]
    tob.matrix_world = arm.matrix_world @ Matrix.Translation(((max(xs) - min(xs)) + 0.2, 0.0, 0.0))
    mat = bpy.data.materials.get('Tisk_nahled')
    if mat is None:
        mat = bpy.data.materials.new('Tisk_nahled'); mat.diffuse_color = (0.55, 0.6, 0.66, 1.0)
    tob.data.materials.clear(); tob.data.materials.append(mat)
    tob['mm_na_jednotku'] = z['mm_na_jednotku']
    n.zprava = _zprava_text(z)
    return tob, z


class SIMON_OT_poza(bpy.types.Operator):
    bl_idname = 'simon.poza'; bl_label = 'Nastavit pózu'; bl_options = {'REGISTER', 'UNDO'}
    bl_description = 'Nastaví postavu do uložené pózy'
    nazev: StringProperty()

    def execute(self, context):
        arm = _kostra()
        if arm is None:
            self.report({'ERROR'}, 'Chybí kostra "%s"' % KOSTRA); return {'CANCELLED'}
        pozy = nacti_pozy(); chyba = _chyba_poz()
        if self.nazev and chyba:
            self.report({'ERROR'}, chyba + '. Oprav ho v záložce Scripting'); return {'CANCELLED'}
        if self.nazev and self.nazev not in pozy:
            self.report({'ERROR'}, 'Póza "%s" neexistuje' % self.nazev); return {'CANCELLED'}
        _priprav_rezim(context); arm.data.pose_position = 'POSE'      # kdyz ma kostra zapnutou klidovou polohu (Rest Position), poza by nebyla videt
        nastav_pozu(arm, pozy.get(self.nazev, {}))
        n = context.scene.simon
        n.aktivni_poza = self.nazev
        _nastav_panel(n, jen_poza=True)       # doporucene nastaveni tisku pro tuhle pozu (vysku, ocko a podstavec nechat)
        ad = arm.animation_data
        if ad and (ad.action or len(ad.nla_tracks)):
            self.report({'WARNING'}, 'Kostra má animaci. Po posunu v čase nebo po otevření souboru její klíče tuhle pózu přepíšou')
        return {'FINISHED'}


class SIMON_OT_uloz_pozu(bpy.types.Operator):
    bl_idname = 'simon.uloz_pozu'; bl_label = 'Uložit aktuální pózu'; bl_options = {'REGISTER', 'UNDO'}
    bl_description = 'Uloží současné natočení kostí, úsměv a nastavení rukou a podpaží pro tisk pod zadaným názvem (stejný název = přepsat)'

    def execute(self, context):
        arm = _kostra(); n = context.scene.simon
        nazev = n.nazev_pozy.strip()
        if arm is None or not nazev:
            self.report({'ERROR'}, 'Zadej název pózy'); return {'CANCELLED'}
        if _chyba_poz():                                # neukladat, jinak by se prepsaly i vsechny ostatni pozy
            self.report({'ERROR'}, _chyba_poz() + ', póza se neuložila. Oprav ho v záložce Scripting'); return {'CANCELLED'}
        _priprav_rezim(context); pozy = nacti_pozy(); d = aktualni_poza(arm)
        kb = usmev_klic(_postava())
        if kb is not None and kb.value > 1e-4:
            d['_usmev'] = round(kb.value, 3)            # usmev je soucast pozy
        # nastaveni tisku: pro prave zvoleny typ vytisku se ulozi to, co je v panelu, pro druhy typ se zdedi po poze, ze ktere
        # tahle vznikla (jinak by se u pozy odvozene z Chill guy vratilo zesileni rukou a zmizelo vyhlazeni podpazi)
        vzor = pozy.get(n.aktivni_poza) or pozy.get(nazev) or {}
        tisk = {t: dict(h) for t, h in vzor.get('_tisk', {}).items()}
        tisk[n.typ.lower()] = {kl: round(getattr(n, kl), 6) for kl in _Z_POZY if abs(getattr(n, kl) - PRESETY[n.typ][kl]) > 1e-6}
        tisk = {t: h for t, h in tisk.items() if h}
        if tisk:
            d['_tisk'] = tisk
        pozy[nazev] = d; uloz_pozy(pozy)
        n.aktivni_poza = nazev
        self.report({'INFO'}, 'Póza "%s" uložena' % nazev)
        return {'FINISHED'}


class SIMON_OT_tisk_model(bpy.types.Operator):
    bl_idname = 'simon.tisk_model'; bl_label = 'Vytvořit tiskový model'; bl_options = {'REGISTER', 'UNDO'}
    bl_description = 'Z aktuální pózy vytvoří vodotěsný model pro tisk (objekt Simon_tisk vedle postavy). Trvá 5 až 20 sekund, Blender mezitím nereaguje'

    def execute(self, context):
        try:
            _postav_tisk(context)
        except Exception as e:
            self.report({'ERROR'}, str(e)); return {'CANCELLED'}
        self.report({'INFO'}, context.scene.simon.zprava)
        return {'FINISHED'}


class SIMON_OT_tisk_export(bpy.types.Operator):
    bl_idname = 'simon.tisk_export'; bl_label = 'Exportovat STL'; bl_options = {'REGISTER', 'UNDO'}      # UNDO: Ctrl+Z po exportu nevrati i pozu pred nim
    bl_description = 'Vytvoří tiskový model z aktuální pózy a uloží ho jako STL (v milimetrech) do složky "tisk" vedle tohoto souboru. Trvá 5 až 20 sekund'

    def execute(self, context):
        n = context.scene.simon
        if not bpy.data.filepath:
            self.report({'ERROR'}, 'Nejdřív soubor ulož (aby bylo jasné, kam STL zapsat)'); return {'CANCELLED'}
        try:
            tob, z = _postav_tisk(context)
            jm = unicodedata.normalize('NFD', n.nazev.strip() or 'moje_poza')      # nazev souboru bez hacku a carek
            jm = bpy.path.clean_name(''.join(c for c in jm if not unicodedata.combining(c)))
            cesta = os.path.join(os.path.dirname(bpy.data.filepath), 'tisk', '%s_%dmm.stl' % (jm, round(n.vyska_mm)))
            export_stl(tob, cesta, z['mm_na_jednotku'])
        except Exception as e:
            self.report({'ERROR'}, str(e)); return {'CANCELLED'}
        n.zprava = _zprava_text(z) + ' | uloženo: ' + os.path.basename(cesta)
        self.report({'INFO'}, 'Uloženo: ' + cesta)
        return {'FINISHED'}


def _zalom(text, context):
    """Rozdeli text na radky podle sirky panelu. Moc dlouhy radek by Blender uprostred zkratil a neslo by ho precist."""
    if context.region is None: return [text]
    p = context.preferences; blf.size(0, p.ui_styles[0].widget.points * p.system.ui_scale); misto = context.region.width - 72 * p.system.ui_scale; radky = ['']
    for slovo in text.split(' '):
        delsi = (radky[-1] + ' ' + slovo).strip()
        if radky[-1] and blf.dimensions(0, delsi)[0] > misto: radky.append(slovo)
        else: radky[-1] = delsi
    return radky


class SIMON_PT_panel(bpy.types.Panel):
    bl_label = 'Simon – pózy a tisk'; bl_idname = 'SIMON_PT_panel'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Simon'

    @classmethod
    def poll(cls, context):
        return _kostra() is not None          # v jinych souborech se panel neukazuje

    def draw(self, context):
        L = self.layout; n = context.scene.simon
        box = L.box(); box.label(text='Pózy', icon='ARMATURE_DATA')
        col = box.column(align=True)
        col.operator('simon.poza', text='A-póza (výchozí)', icon='LOOP_BACK').nazev = ''
        for jm in nacti_pozy():
            col.operator('simon.poza', text=jm).nazev = jm
        if _chyba_poz():
            box.label(text='Pózy nejdou načíst:', icon='ERROR')
            for radek in _zalom(_chyba_poz(), context): box.label(text=radek)
        kb = usmev_klic(_postava())
        if kb is not None:
            box.prop(kb, 'value', text='Úsměv', slider=True)
        c = box.column(align=True)
        for radek in _zalom('Vlastní póza: vyber kostru, zmáčkni Ctrl+Tab a otáčej kostmi (R)', context): c.label(text=radek)
        r = box.row(align=True); r.prop(n, 'nazev_pozy', text=''); r.operator('simon.uloz_pozu', text='Uložit', icon='ADD')
        box = L.box(); box.label(text='3D tisk', icon='MESH_MONKEY')
        box.prop(n, 'typ', text='Typ'); box.prop(n, 'vyska_mm')
        r = box.row(); r.prop(n, 'ocko'); s = r.row(); s.enabled = n.ocko; s.prop(n, 'ocko_dira_mm', text='díra mm')
        box.prop(n, 'podstavec'); box.prop(n, 'ruce_meritko'); box.prop(n, 'zesileni_mm'); box.prop(n, 'vyhlazeni_podpazi')
        box.operator('simon.tisk_model', icon='MOD_REMESH')
        box.prop(n, 'nazev', text='Soubor'); box.operator('simon.tisk_export', icon='EXPORT')
        if n.zprava:
            c = box.column(align=True)
            for cast in n.zprava.split(' | '):
                for radek in _zalom(cast, context): c.label(text=radek)


_TRIDY = (SIMON_Nastaveni, SIMON_OT_poza, SIMON_OT_uloz_pozu, SIMON_OT_tisk_model, SIMON_OT_tisk_export, SIMON_PT_panel)


def _vyber_zalozku():
    """Po otevreni souboru rovnou prepne postranni panel na tuhle zalozku. Zalozky vznikaji az prvnim vykreslenim okna, proto se to
    zkousi znovu, dokud se to nepovede (nejvys tri vteriny)."""
    hotovo = False; _vyber_zalozku.pokus += 1
    for okno in bpy.context.window_manager.windows:
        for plocha in okno.screen.areas:
            for cast in plocha.regions if plocha.type == 'VIEW_3D' else ():
                if cast.type != 'UI' or cast.width < 2: continue
                try: cast.active_panel_category = SIMON_PT_panel.bl_category; hotovo = True; plocha.tag_redraw()
                except Exception: pass
    return None if hotovo or _vyber_zalozku.pokus > 10 else 0.3


def register():
    for c in _TRIDY:
        try:
            bpy.utils.register_class(c)
        except ValueError:
            bpy.utils.unregister_class(c); bpy.utils.register_class(c)
    bpy.types.Scene.simon = PointerProperty(type=SIMON_Nastaveni)
    if not bpy.app.background and not bpy.app.timers.is_registered(_vyber_zalozku):
        _vyber_zalozku.pokus = 0; bpy.app.timers.register(_vyber_zalozku, first_interval=0.3)


def unregister():
    if bpy.app.timers.is_registered(_vyber_zalozku): bpy.app.timers.unregister(_vyber_zalozku)
    if hasattr(bpy.types.Scene, 'simon'):
        del bpy.types.Scene.simon
    for c in reversed(_TRIDY):
        try: bpy.utils.unregister_class(c)
        except Exception: pass


if __name__ == '__main__':
    register()
