# 03 — بثّ العالم (World Streaming)

`Assets/Scripts/Behaviours/World/WorldSystem.cs` (977 سطر) و `Cell.cs` (614 سطر).

النظام الأكثر نضجاً هندسياً في المشروع، ومستقل تماماً عن أصول GTA:
`WorldSystem<T>` عام (generic) ويعمل مع أي نوع كائن.

## المشكلة

خريطة سان أندرياس فيها عشرات الآلاف من الكائنات الثابتة على مساحة 6×6 كم.
لا يمكن تفعيلها كلها. نحتاج إجابة رخيصة جداً، كل إطار، على سؤال:
**"أي الكائنات يجب أن تكون مرئية الآن؟"**

## الحل: شبكة مكانية + نقاط تركيز

### `FocusPoint` — نقطة تركيز

```csharp
public sealed class FocusPoint
{
    public long Id { get; } = FocusPointIdGenerator.GetNextId();
    public float Radius { get; internal set; }
    public Vector3 Position { get; internal set; }
}
```

أي شيء يستحق أن "يكشف" العالم حوله يسجّل نفسه كنقطة تركيز:
كاميرا اللاعب، شخصيات اللاعبين على الخادم، وأي كائن آخر تريده.
النظام يدعم عدداً غير محدود منها — وهذا ما يجعله يعمل في اللعب الشبكي
حيث يوجد عدة لاعبين في أماكن متباعدة.

```csharp
// Ped.Start() — لاعبون و NPCs بمعاملات مختلفة
if (this.PlayerOwner != null)
    this.Cell.RegisterFocusPoint(this.transform, PedManager.Instance.playerPedFocusPointParameters);
else
    this.Cell.RegisterFocusPoint(this.transform, PedManager.Instance.npcPedFocusPointParameters);
```

### `Area` — خلية الشبكة

```csharp
public class Area
{
    internal List<T> objectsInside;
    internal HashSet<FocusPoint> focusPointsThatSeeMe;   // ← جوهر الفكرة
    internal bool isMarkedForUpdate;
    public bool WasVisibleInLastUpdate { get; internal set; }
}
```

قرار الرؤية تافه الحساب:

```csharp
private static bool ShouldAreaBeVisible(Area area)
    => area.focusPointsThatSeeMe != null && area.focusPointsThatSeeMe.Count > 0;
```

**لا حساب مسافات إطلاقاً في المسار الساخن.** المسافات تُحسب مرة واحدة فقط
عندما تتحرّك نقطة تركيز بما يكفي لتغيير مجموعة الخلايا التي تغطيها.
هذا انعكاس للمسؤولية: بدل أن يسأل كل كائن "هل أنا قريب من اللاعب؟"،
تُعلن نقطة التركيز للخلايا "أنا أراكِ".

### التخزين والحدود

```csharp
_areas = new Area[_xzAxisInfo.numAreasPerAxis, _yAxisInfo.numAreasPerAxis, _xzAxisInfo.numAreasPerAxis];

// +2 إضافيان للمواضع خارج حدود العالم
axisInfo.numAreasPerAxis = (ushort)(worldSystemParams.numAreasPerAxis + 2);
```

الخليتان الإضافيتان على كل محور تمثّلان "ما قبل اللانهاية" و"ما بعد اللانهاية".
بهذا لا يحتاج الكود أبداً لفحص الحدود (`bounds check`) — أي موضع مهما كان
شاذاً يُسقَط في خلية صالحة. تفصيل صغير يحذف فئة كاملة من الأخطاء.

الخلايا تُنشأ كسولاً (`lazy`): `Area` تُخصَّص فقط عند إضافة أول كائن أو أول
نقطة تركيز إليها. عالم 100×3×100 = 30,000 خلية لا يعني 30,000 كائن مُخصَّص.

## مستويات المسافة — الفكرة الأهم للأداء

`WorldSystemWithDistanceLevels<T>` يشغّل **عدة شبكات متوازية**، كل واحدة
بدقة مختلفة، لكائنات ذات مسافات رسم مختلفة:

```csharp
// Cell.cs
public float[] drawDistancesPerLayers = { 301, 801, 1501 };
public ushort[] xzWorldSystemNumAreasPerDrawDistanceLevel = { 100, 100, 100 };
public int WorldSize => 6000;
public uint yWorldSystemSize = 25000;
public ushort yWorldSystemNumAreas = 3;
```

الكائن يُوضع في الشبكة المناسبة حسب مسافة رسمه:

```csharp
_worldSystem.AddObjectToArea(
    staticGeometry.transform.position,
    (staticGeometry.ObjectDefinition?.DrawDist ?? 0) * this.drawDistanceMultiplier,
    staticGeometry);
```

**لماذا هذا مهم؟** صندوق قمامة مسافة رسمه 50 متراً وناطحة سحاب مسافة رسمها
1500 متر لا يجب أن يخضعا لنفس دقّة الشبكة. لو استخدمنا شبكة واحدة، إما أن
تكون خشنة (فنُفعّل آلاف الصناديق بلا داعٍ) أو ناعمة (فنمرّ على آلاف الخلايا
للعثور على ناطحة السحاب).

لاحظ المحور الرأسي: 25,000 وحدة بثلاث خلايا فقط. العوالم في ألعاب العالم
المفتوح مسطّحة عملياً — تقسيم رأسي ناعم هدر خالص. (الـ 25,000 كبيرة لأن
المشروع يزيح المناطق الداخلية إلى `interiorHeightOffset = 5000f` بدل
استخدام مشاهد منفصلة — حيلة ذكية لتجنّب تحميل المشاهد.)

## ميزانية الإطار — الجزء الحاسم

اكتشاف أن خلية أصبحت مرئية رخيص. **تفعيل محتواها غالٍ** (إنشاء الشبكات،
تحميل التكستشرات، ربط نماذج الاصطدام). لذلك التفعيل يمرّ بطابور محدود بالزمن:

```csharp
// Cell.cs
public ushort maxTimeToUpdatePerFrameMs = 10;
private readonly SortedSet<AreaWithDistance> _areasToUpdate = new(new AreaWithDistanceComparer());

private void Update()
{
    _updateTimeLimitStopwatch.Restart();

    this.FocusPointManager.Update();
    _worldSystem.Update();              // رخيص: يعلّم الخلايا فقط

    while (true)
    {
        if (_areasToUpdate.Count == 0 && _numElementsInBufferOfAreasToUpdate == 0)
            break;

        if (_updateTimeLimitStopwatch.ElapsedMilliseconds >= this.maxTimeToUpdatePerFrameMs)
            break;                      // ← نفدت ميزانية الإطار، أكمل لاحقاً

        // ... عالج الخلية التالية (الأقرب أولاً)
    }
}
```

ثلاث نقاط تصميمية هنا:

1. **الترتيب بالقرب**: `SortedSet` مرتّبة بالمسافة — الخلايا الأقرب تُحمّل أولاً.
   اللاعب يرى ما حوله يظهر قبل ما هو بعيد.
2. **المقارن حتمي دائماً**: خليتان قد تتساويان في المسافة (من شبكتين مختلفتين)،
   فيُفصل بينهما بالـ `Id`:
   ```csharp
   // solve potential problem that 2 areas have same distance
   return a.area.Id.CompareTo(b.area.Id);
   ```
   بدون هذا، `SortedSet` تعتبرهما نفس العنصر وتفقد إحداهما صامتة.
3. **مخزن وسيط بحجم 64**: التكرار المباشر على `SortedSet` مع الحذف منها كارثي
   للأداء. الكود ينسخ 64 عنصراً إلى مصفوفة ثم يعالجها — بتعليق صريح في المصدر:
   ```csharp
   /*_areasToUpdate.CopyTo();     // very good
     _areasToUpdate.ExceptWith(); // seems good
     _areasToUpdate.UnionWith();  // catastrophic*/
   ```

## الحماية من التعديل المتزامن

```csharp
private void ThrowIfConcurrentModification()
{
    if (_isInUpdate)
        throw new ConcurrentModificationException();
}
```

تُستدعى في بداية كل دالة عامة تعدّل الحالة. السبب: `NotifyAreaChangedVisibility`
يستدعي كوداً خارجياً (callback) قد يضيف أو يحذف كائنات أثناء التكرار.
الانهيار الفوري بخطأ واضح أفضل بكثير من فساد صامت في البيانات.

## نقاط التركيز ذات الذيل الزمني

```csharp
public struct FocusPointParameters
{
    public bool  hasRevealRadius;
    public float revealRadius;
    public float timeToKeepRevealingAfterRemoved;   // ← الذكي

    public static FocusPointParameters Default => new(true, 150f, 3f);
}
```

عند إزالة نقطة تركيز، تبقى فعّالة 3 ثوانٍ إضافية. هذا يمنع "الخفقان":
شخصية تموت وتُستبدل، أو لاعب يتنقّل ذهاباً وإياباً عبر حدّ خلية — فبدل
تفريغ العالم وإعادة تحميله فوراً، هناك فترة سماح.

## ما نأخذه لـ Master-of-losers

**متى تحتاج هذا أصلاً؟** إن كانت خريطتك أقل من ~2000 كائن ثابت، **لا تبنِه**.
الـ frustum culling في Unity يكفي. النظام هذا حلٌّ لمشكلة عالم مفتوح 6×6 كم.

عندما تحتاجه، هذه هي الأفكار مرتّبة بالقيمة:

| # | الفكرة | القيمة |
|---|---|---|
| 1 | **ميزانية زمنية للإطار** (`maxTimeToUpdatePerFrameMs`) | الأعلى — تمنع التقطيع (stutter) عند التحميل. طبّقها حتى لو لم تبنِ باقي النظام |
| 2 | **معالجة الأقرب أولاً** | يجعل التحميل غير مرئي للاعب عملياً |
| 3 | **`focusPointsThatSeeMe`** — عكس اتجاه الاستعلام | يحذف حساب المسافات من المسار الساخن كلياً |
| 4 | **الذيل الزمني** لنقاط التركيز | يمنع الخفقان عند الحدود |
| 5 | **مستويات مسافة متعددة** | مهم فقط عند تفاوت أحجام الكائنات بشكل كبير |
| 6 | **خليتان إضافيتان للحدود** | يحذف كل فحوصات الحدود |

**بديل أبسط للبداية:** `WorldSystem<T>` بشبكة واحدة، بدون مستويات مسافة،
بدون محور Y (شبكة ثنائية الأبعاد XZ فقط). هذا يختصر الكود من 977 سطراً
إلى ~200 سطر ويغطي 90% من الحالات.

**تحذير:** لا تنسخ `Cell.cs` — نصفه تحميل خرائط GTA (`.ipl`/`.ide`)،
والمركبات المتوقفة، ومداخل المباني. انسخ `WorldSystem.cs` فقط
واكتب المُنسّق (`Cell` المقابل) بنفسك.
