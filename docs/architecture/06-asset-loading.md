# 06 — تحميل الأصول والعمل غير المتزامن

`Assets/Scripts/Behaviours/Loader.cs` + `Assets/UGameCoreUtilities/BackgroundJobRunner.cs`
و `AsyncLoader.cs`.

> **ملاحظة مهمة:** *ما* يُحمَّل هنا خاص بـ GTA تماماً (أرشيفات `.img`،
> نماذج `.dff`، تكستشرات `.txd`). **الآلية** التي يُحمَّل بها عامة بالكامل
> وقابلة للاستخدام مع أي مصدر أصول. هذه الوثيقة عن الآلية.

## `Loader` — خطوات تحميل قابلة للتسجيل

بدل دالة تهيئة عملاقة، التحميل قائمة من الخطوات المعلَنة:

```csharp
public class LoadingStep
{
    public IEnumerator   Coroutine     { get; }   // خطوة ممتدة عبر إطارات
    public System.Action LoadFunction  { get; }   // أو خطوة فورية
    public string        Description   { get; }
    public float         EstimatedTime { get; }   // للتقدّم التقريبي
    public float         TimeElapsed   { get; internal set; }
    public bool          CompletedSuccessfully { get; set; }
}
```

والتسلسل الفعلي في المشروع (لاحظ الأزمان المقدَّرة — إنها قياسات حقيقية):

```csharp
new LoadingStep(StepConfigure,        "Configuring",              0f),
new LoadingStep(StepSelectGTAPath(),  "Select path to GTA",       0.0f),   // كوروتين
new LoadingStep(StepLoadArchives,     "Loading archives",         1.7f),
new LoadingStep(StepLoadCollision,    "Loading collision files",  0.9f),
new LoadingStep(StepLoadItemInfo,     "Loading item info",        2.4f),
new LoadingStep(StepLoadAnimGroups,   "Loading animation groups", 0.02f),
new LoadingStep(StepLoadMap,          "Loading map",              2.1f),
// ... ثم خطوات العالم
new LoadingStep(() => Cell.Instance.CreateStaticGeometry(), "Creating static geometry", 5.8f),
new LoadingStep(() => Cell.Instance.InitStaticGeometry(),   "Init static geometry",     0.35f),
```

### أربع خصائص تستحق النسخ

**1. التقدّم مرجَّح بالزمن الحقيقي لا بعدد الخطوات**

```csharp
m_totalEstimatedLoadingTime = m_loadingSteps.Sum(step => step.EstimatedTime);
```

شريط تقدّم مبني على "الخطوة 7 من 15" يكذب: خطوة الـ 5.8 ثانية وخطوة
الـ 0.02 ثانية ليستا متساويتين. الترجيح بالزمن المقدَّر يعطي شريطاً
يتحرّك بانتظام تقريبي — وهذا كل ما يريده اللاعب.

**2. كل خطوة تُقاس، والقياس يُطبع**

```csharp
step.TimeElapsed = stopwatchForSteps.ElapsedMilliseconds;
Debug.LogFormat("{0} - finished in {1} ms", step.Description, step.TimeElapsed);
```

بهذا تُحدَّث الأرقام المقدَّرة من قياسات فعلية، وتعرف فوراً أي خطوة تباطأت
بعد تغيير ما. **افعل هذا** — كلفته سطر واحد وقيمته دائمة.

**3. مقاطع Profiler مسمّاة**

```csharp
UnityEngine.Profiling.Profiler.BeginSample($"Loading step: {step.Description}");
step.LoadFunction();
UnityEngine.Profiling.Profiler.EndSample();
```

في Unity Profiler ترى اسم الخطوة مباشرة بدل بحر من `MoveNext()`.

**4. `yield return null` في أماكن مدروسة**

```csharp
// wait a few frames - to "unblock" the program, and to let other scripts
// initialize before registering their loading steps
yield return null;
yield return null;
```

الانتظار الأول يسمح لسكربتات أخرى بتسجيل خطواتها — أي أن نظام التحميل
**قابل للتوسعة من الخارج**؛ إضافة (plugin) تستطيع إدخال خطوة خاصة بها.
راجع [08](08-extensibility.md).

والانتظار الثاني موثَّق بتعليق يستحق القراءة:

```csharp
// wait some more time before going to next step, because sometimes Unity does something
// in the background at the end of a frame, eg. it updates Collider positions if you changed them
yield return null;
```

هذا نوع المعرفة التي لا تُكتسب إلا بالتصحيح المؤلم: `Collider` المُنشأ
في إطار لا يكون في موضعه الصحيح حتى نهاية ذلك الإطار. أي خطوة تنشئ
مصادمات ثم خطوة تالية تُلقي أشعة عليها ستفشل بدون هذا الانتظار.

**5. الاستئناف بعد الخطأ**

```csharp
if (step.CompletedSuccessfully) { m_currentStepIndex++; continue; }
```

فشل التحميل لا يعني البدء من الصفر. أعِد المحاولة فتُتخطّى الخطوات
الناجحة. مفيد جداً في خطوة "اختر مسار اللعبة" حيث يُخطئ المستخدم كثيراً.

## `BackgroundJobRunner` — خيط خلفي بأولويات

للعمل الثقيل الذي لا يمسّ واجهة Unity البرمجية (قراءة القرص، فكّ الضغط، التحليل):

```csharp
public struct Job<T>
{
    public System.Func<T>              action;           // يعمل في الخيط الخلفي
    public System.Action<T>            callbackSuccess;  // يعمل في الخيط الرئيسي
    public System.Action<System.Exception> callbackError;
    public System.Action<T>            callbackFinish;
    public float priority;
}
```

### التسجيل — آمن للخيوط، وحتمي

```csharp
public void RegisterJob<T>(Job<T> job)
{
    if (null == job.action)   throw new ArgumentException("Job must have an action");
    if (0f == job.priority)   throw new ArgumentException("You forgot to assign job priority");

    lock (_lastJobIdLockObject)
    // make sure that changing id and adding new job is atomic operation, otherwise
    // multiple threads accessing this part of code can cause the jobs to be inserted out of order
    {
        j.id = ++_lastJobId;
        _threadParameters.jobs.Add(j);
    }
}
```

نقطتان:
- **الأولوية إلزامية.** رمي استثناء عند `priority == 0` بدل قيمة افتراضية
  صامتة. هذا يجبر كل مستدعٍ على التفكير في ترتيب مهمّته.
- **القفل يشمل توليد المعرّف والإضافة معاً.** فصلهما يسمح لخيطين بإدخال
  المهام بترتيب معكوس عن ترتيب معرّفاتها.

### الاستهلاك — بميزانية زمنية

نفس نمط [بثّ العالم](03-world-streaming.md):

```csharp
public void UpdateJobs(ushort maxTimeToUpdateMs)
{
    ThreadHelper.ThrowIfNotOnMainThread();   // ← تأكيد صريح
    this.UpdateJobsInternal(maxTimeToUpdateMs);
}

void UpdateJobsInternal(ushort maxTimeToUpdateMs)
{
    _stopwatch.Restart();
    while (true)
    {
        if (maxTimeToUpdateMs != 0 && _stopwatch.ElapsedMilliseconds >= maxTimeToUpdateMs)
            break;                                    // نفدت الميزانية

        // ينقل 256 مهمة دفعة واحدة من الطابور المتزامن
        int numCopied = _threadParameters.processedJobs.DequeueToQueue(_processedJobsBuffer, 256);
        if (numCopied == 0) break;
        // ... استدعِ الـ callbacks
    }
}
```

- `ThrowIfNotOnMainThread()` — استدعاء الـ callbacks من خيط خاطئ ينتج
  انهيارات غامضة في Unity. التأكيد الصريح يحوّلها إلى خطأ واضح.
- النقل بدفعات (256) من الطابور المتزامن إلى طابور محلي يقلّل التنازع
  على القفل من مرة لكل مهمة إلى مرة لكل 256.
- كل callback مغلَّف بـ `F.RunExceptionSafe` — مهمة فاشلة واحدة لا توقف
  الطابور كله.

## ما يعترف به المشروع بأنه غير محلول

من `Docs/AsyncAssetLoading.md` — قياسات حقيقية تستحق القراءة:

> - loading from disk (mostly around 20 ms, up to 70 ms, but for some txds it goes to 100 ms)
> - creating mesh (mostly around 10 ms, but can go up to 100 ms)
> - attach collision model (... in some cases more than 100 ms)
>
> **TODO**
> - create meshes asyncly
> - attach collision model asyncly

المشكلة الجوهرية: القراءة من القرص تحدث في الخيط الخلفي، لكن **بناء
الشبكة (Mesh) يجب أن يحدث في الخيط الرئيسي** لأن واجهة Unity البرمجية
ليست آمنة للخيوط. فتبقى ذروات 100ms.

**الحل الحديث الذي لم يكن متاحاً وقت كتابة المشروع:**
`Mesh.AllocateWritableMeshData` / `Mesh.ApplyAndDisposeWritableMeshData`
تسمحان ببناء بيانات الشبكة في خيط عامل (أو Job System) ثم الرفع في
الخيط الرئيسي بكلفة ضئيلة. إن كنا سنبني تحميلاً ديناميكياً، هذا هو المسار.

## ما نأخذه لـ Master-of-losers

**هل نحتاج هذا؟** إن كانت كل أصولنا في الـ build وتُحمَّل عبر
`Addressables` أو `Resources`، فالكثير من هذا غير ضروري — Unity توفّره.
لكن هذه الأنماط تبقى مفيدة:

| النمط | متى نحتاجه |
|---|---|
| خطوات تحميل مسجَّلة + تقدير زمني | أي شاشة تحميل. طبّقه من البداية |
| قياس وطباعة زمن كل خطوة | دائماً — سطر واحد بقيمة دائمة |
| ميزانية زمنية عند استهلاك النتائج | أي عمل غير متزامن على الإطلاق |
| `ThrowIfNotOnMainThread()` | أي كود متعدد الخيوط |
| أولوية إلزامية للمهام | عند وجود أكثر من نوع مهمة خلفية |
| النقل بدفعات من الطوابير المتزامنة | عند تجاوز آلاف المهام |

**استخدم أدوات Unity الحديثة بدل إعادة البناء:**
- `Addressables` بدل نظام الأرشيف — تحميل غير متزامن، مرجعية بالعدّ، تحديثات محتوى.
- `Unity Job System` + `Burst` بدل `BackgroundJobRunner` للعمل الحسابي.
- `Mesh.AllocateWritableMeshData` لتوليد الشبكات — يحلّ المشكلة التي لم يحلّها المشروع.

`BackgroundJobRunner` يبقى مفيداً لعمل I/O المُدار (قراءة ملفات، شبكة، تحليل JSON)
حيث لا ينفع Job System.
