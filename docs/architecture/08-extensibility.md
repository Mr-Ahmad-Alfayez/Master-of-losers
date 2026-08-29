# 08 — التوسعة: أنماط اللعب، الإضافات، الإعدادات

ثلاث آليات تجعل المحرّك قابلاً للبناء عليه دون تعديله.

## `GameModeManager` — أنماط اللعب

الملف كله ~80 سطراً. `Assets/Scripts/GameModes/GameModeManager.cs`.

```csharp
public class GameModeInfo
{
    public string        Name { get; }
    public string        Description { get; }
    public System.Action ActivationCallback { get; }
}

public void RegisterGameMode(GameModeInfo gameModeInfo) => m_gameModes.Add(gameModeInfo);
```

نمط اللعب ليس واجهة (interface) بعشر دوال يجب تنفيذها — هو **اسم + وصف
+ دالة تفعيل واحدة**. النمط يفعل ما يشاء داخل تلك الدالة: يشترك في أحداث،
يضيف مكوّنات، يستبدل مُولّد نقاط الظهور.

### دورة الحياة: اختيار ثم تفعيل

```csharp
protected override void OnSingletonStart()
{
    NetManager.Instance.onServerStatusChanged += OnServerStatusChanged;
}

private void OnServerStatusChanged()
{
    if (!NetStatus.IsServer) return;
    if (null == m_selectedGameMode) return;
    ActivateGameMode(m_selectedGameMode);      // ← عند بدء الخادم، لا قبله
}

public void SelectGameMode(GameModeInfo gameModeInfo)
{
    if (m_activeGameMode != null)
        throw new Exception("Can not select game mode if there is an active game mode");
    m_selectedGameMode = gameModeInfo;
}
```

الفصل بين **الاختيار** (في القائمة، قبل بدء الخادم) و**التفعيل**
(لحظة بدء الخادم) هو الجزء الصحيح. نمط اللعب يبدأ عندما تكون كل الأنظمة
جاهزة، لا في وقت عشوائي أثناء التهيئة.

والحماية صريحة وصاخبة:

```csharp
if (m_activeGameMode == gameModeInfo)
    throw new Exception($"...it is already activated");
throw new Exception($"...another one ('{m_activeGameMode.Name}') is already activated");
```

نمطان نشطان في وقت واحد حالة فساد لا يمكن التعافي منها — الانهيار
برسالة واضحة أفضل من سلوك غامض.

**النقص الواضح:** لا توجد دالة إلغاء تفعيل. لا يمكن تبديل نمط اللعب
دون إعادة تشغيل الخادم. **أضِف `DeactivationCallback` من البداية** —
إضافتها لاحقاً تعني مراجعة كل نمط كُتب.

## `PluginManager` — تحميل DLL وقت التشغيل

```csharp
public abstract class PluginBase { }        // علامة فقط، بلا أعضاء

public static string[] PluginDirectories => new[]
{
    #if UNITY_EDITOR
    Path.Combine(Application.dataPath, $"..{Path.DirectorySeparatorChar}SAU_Plugins"),
    #else
    Path.Combine(Application.dataPath, "SAU_Plugins"),
    #endif
};

bool LoadPlugin(string pluginFilePath)
{
    return F.RunExceptionSafe(() =>
    {
        var asm = Assembly.LoadFrom(pluginFilePath);
        var pluginTypes = asm.GetTypes()
            .Where(t => typeof(PluginBase).IsAssignableFrom(t) && !t.IsAbstract);
        pluginTypes.ForEach(t => Activator.CreateInstance(t));   // ← المُنشئ هو نقطة الدخول
    },
    $"error loading plugin from '{pluginFilePath}': ");
}
```

`PluginBase` صنف مجرّد فارغ تماماً. الإضافة تفعل كل شيء في **مُنشئها**.
لا واجهة `Initialize()`، لا `Update()`، لا عقد. الإضافة تسجّل نفسها فيما
تريد (نمط لعب، حدث، خطوة تحميل) وانتهى.

وتفصيلان صغيران مهمان:

```csharp
Array.Sort(filePaths);   // sort files manually to prevent undefined behavior
```

ترتيب `Directory.GetFiles` غير مضمون عبر أنظمة التشغيل. بدون الترتيب،
إضافتان تتفاعلان قد تُحمَّلان بترتيب مختلف على Windows وLinux —
وهذا نوع الخلل الذي يستغرق أياماً لتشخيصه.

```csharp
foreach (var f in allFiles) if (LoadPlugin(f)) numLoaded++;
Debug.Log($"Loaded {numLoaded}/{allFiles.Count} plugins");
```

إضافة فاشلة لا توقف الباقي، والعدّاد يظهر الفشل بدل إخفائه.

### تحذيران قبل النسخ

**الأمان:** `Assembly.LoadFrom` تنفّذ كوداً عشوائياً بصلاحيات اللعبة كاملة.
مقبول لأداة تعديل (modding) على جهاز اللاعب؛ **غير مقبول إطلاقاً** لأي
شيء يُحمَّل من الشبكة أو من خادم اللعبة.

**المنصّات:** لا يعمل على IL2CPP — أي لا iOS، ولا Android في وضع IL2CPP،
ولا consoles. إن كانت هذه منصّات مستهدفة، ستحتاج نموذج توسعة مختلفاً
(Addressables + `ScriptableObject` + بيانات، بدل كود).

## نظام الإعدادات — طبقتان مع استبدال

`UGameCoreUtilities/Config.cs`.

```csharp
private static JObject _root = new JObject();   // القيم الافتراضية (مرفقة مع اللعبة)
private static JObject _user = new JObject();   // config.user.json (تعديلات اللاعب)

private static TVal Get<TVal>(string key)
{
    Load();
    var userVal = _user[key];
    if (userVal != null)
        return ConvertVal<TVal>(userVal);       // ← المستخدم يطغى
    return ConvertVal<TVal>(_root[key]);
}
```

ملفان: افتراضي وملف مستخدم يطغى عليه. النتيجة أن تحديث اللعبة يستطيع
إضافة إعدادات جديدة دون مسح تخصيصات اللاعب — وهي مشكلة حقيقية في
أنظمة الإعدادات ذات الملف الواحد.

### الاستبدال في المسارات

```csharp
public static string GetPath(string key) => ReplaceSubstitutions(GetString(key));

public static string[] GetPaths(string key) =>
    Get<JArray>(key).Select(x => ReplaceSubstitutions((string)x)).ToArray();
```

يسمح بـ:

```jsonc
{
  "game_dir": "",
  "item_paths": [
    "${game_dir}/data/gta.dat",
    "${game_dir}/data/vehicles.ide"
  ]
}
```

قيمة واحدة (`game_dir`) يضبطها المستخدم، وكل المسارات تُشتق منها.
نمط بسيط وقوي — يستحق النسخ لأي إعداد فيه مسارات.

### إعدادات مكتوبة بأنواع فوق الطبقة العامة

`Assets/Scripts/Settings/` — 7 ملفات: `CameraSettings`, `InputSettings`,
`MiscSettings`, `NetSettings`, `QualitySettings`, `SoundSettings`, `WorldSettings`.

كل واحد يغلّف مفاتيح `Config` النصّية بخصائص مكتوبة بأنواع، ويولّد
واجهة الإعدادات تلقائياً. الفصل صحيح: التخزين عام ونصّي (`Config`)،
والعرض مكتوب بأنواع ومقسّم بالمجال.

## نقاط التوسعة الأخرى

المشروع يفتح نفسه بأربع طرق إضافية:

**1. أحداث ساكنة عامة** — أي كود يستطيع الاستماع بلا تعديل المحرّك:
```csharp
Ped.onDamaged                  += ...;
Ped.onAwake / onStart          += ...;
Vehicle.onDamaged              += ...;
Weapon.onWeaponConductedAttack += ...;
Loader.onLoadingFinished       += ...;
```

**2. خطوات تحميل قابلة للتسجيل** — راجع [06](06-asset-loading.md):
```csharp
// Loader ينتظر إطارين ليسمح للسكربتات الأخرى بتسجيل خطواتها
yield return null;
yield return null;
```

**3. نظام أوامر** — `Assets/Scripts/Commands/` + RCON، يسمح بإضافة أوامر
كونسول/إدارية من إضافة خارجية.

**4. نظام إحصاءات** — `Assets/Scripts/Stats/`، يسجّل عارضين لعرض معلومات
تشخيصية على الشاشة.

## ما نأخذه لـ Master-of-losers

**خذ الآن، لا لاحقاً:**

1. **`GameModeManager`** — 80 سطراً بقيمة معمارية كبيرة. **لكن أضِف
   `DeactivationCallback` من اليوم الأول.**
2. **الأحداث الساكنة العامة** على الأنظمة الأساسية (شخصية، سلاح، مركبة،
   محمّل). هذا ما يجعل نمط اللعب قادراً على العمل دون تعديل المحرّك.
   وهو أيضاً ما يجعل الذكاء الاصطناعي يعمل بلا استقصاء — راجع [02](02-ped-ai.md).
3. **الإعدادات بطبقتين** (افتراضي + مستخدم) مع الاستبدال في المسارات.
4. **`Array.Sort` على الملفات المكتشفة** — أينما كان الاكتشاف من نظام الملفات.

**فكّر مرتين:**

- **`PluginManager` بـ DLL** — قوي، لكنه يقيّدك بـ Mono ويفتح ثغرة أمنية.
  إن كان دعم التعديل (modding) هدفاً صريحاً، ابنِه. وإلا، فـ
  `ScriptableObject` + Addressables يغطي معظم ما تريده بأمان وبدعم كل المنصّات.

**النمط العام الذي يستحق الاستيعاب:**

> المحرّك لا يعرف شيئاً عن اللعبة. اللعبة تسجّل نفسها في المحرّك.

هذا ما يجعل نفس القاعدة تصلح لأنماط لعب متعددة. Master-of-losers يجب أن
تُبنى كـ"نمط لعب" فوق قاعدة عامة، لا كتعديل داخل القاعدة نفسها — حتى لو
كانت هي النمط الوحيد اليوم.
