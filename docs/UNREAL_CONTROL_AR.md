# التحكم بمشروع Unreal عبر Claude Code

هذا الدليل يشرح كيف تجعل Claude Code يتحكم فعلياً بمشروع Unreal Engine على جهازك:
تشغيل أوامر داخل المحرر وهو مفتوح، بناء المشروع، وتعبئته.

---

## 1. تشغيل Claude Code على جهازك

الجلسات التي تعمل من المتصفح تشتغل داخل حاوية سحابية معزولة ولا ترى جهازك.
للتحكم بمشروع Unreal حقيقي يجب تشغيل Claude Code محلياً:

```bash
# macOS / Linux / WSL
curl -fsSL https://claude.ai/install.sh | bash

# Windows PowerShell
irm https://claude.ai/install.ps1 | iex
```

ثم افتح الطرفية داخل مجلد مشروع Unreal ونفّذ:

```bash
claude
```

لمنح الوصول إلى مجلدات إضافية (مثل مجلد المحرك أو مجلد الأصول الخام):

```bash
claude --add-dir "C:\Program Files\Epic Games\UE_5.4" --add-dir "D:\RawAssets"
```

للتحكم بمستوى الصلاحيات: `Shift+Tab` للتبديل بين الأوضاع، و `/permissions` لإضافة
قواعد سماح دائمة.

---

## 2. تفعيل التحكم داخل المحرر (Python Remote Execution)

هذه هي الطريقة الرسمية التي تسمح لسكربت خارجي بتنفيذ أوامر داخل محرر Unreal
وهو يعمل — بدون أي إضافات طرف ثالث.

1. في المحرر: **Edit → Plugins** وفعّل:
   - `Python Editor Script Plugin`
   - `Editor Scripting Utilities`
2. أعد تشغيل المحرر.
3. **Edit → Project Settings → Plugins → Python** وفعّل:
   - `Enable Remote Execution`
   - تحقق من `Remote Execution Multicast Group` (الافتراضي `239.0.0.1:6766`)
   - إن كان لديك أكثر من كرت شبكة، اضبط
     `Remote Execution Multicast Bind Address` على `127.0.0.1`
4. أعد تشغيل المحرر وأبقه مفتوحاً.

### التحقق من الاتصال

```bash
python Tools/ue_remote.py --list-nodes
```

يجب أن يظهر سطر يحمل اسم المشروع ومعرّف المحرر.

### أمثلة التشغيل

```bash
# تنفيذ عبارة
python Tools/ue_remote.py -c "print(unreal.SystemLibrary.get_engine_version())"

# تقييم تعبير وإرجاع قيمته
python Tools/ue_remote.py -e "len(unreal.EditorAssetLibrary.list_assets('/Game'))"

# تنفيذ ملف كامل داخل المحرر
python Tools/ue_remote.py -f Tools/ue_snippets/list_assets.py
python Tools/ue_remote.py -f Tools/ue_snippets/level_report.py
python Tools/ue_remote.py -f Tools/ue_snippets/take_screenshot.py
```

إن لم يُعثر على المحرك تلقائياً، حدّد مساره:

```bash
# متغيّر بيئة (يُفضّل)
export UE_ENGINE_DIR="/Users/Shared/Epic Games/UE_5.4"
# أو مباشرة
python Tools/ue_remote.py --engine-dir "C:\Program Files\Epic Games\UE_5.4" --list-nodes
```

بهذا يستطيع Claude Code قراءة حالة المشروع، إنشاء وتعديل الأصول، تحريك الـ Actors،
تشغيل الاختبارات، والتقاط صور من الـ Viewport — كل ذلك داخل محرر مفتوح.

---

## 3. البناء والتعبئة من سطر الأوامر

هذه الأوامر لا تحتاج محرراً مفتوحاً.

**توليد ملفات المشروع بعد تعديل كود C++:**

```bash
# Windows
"C:\Program Files\Epic Games\UE_5.4\Engine\Build\BatchFiles\Build.bat" ^
  MasterOfLosersEditor Win64 Development -Project="%CD%\MasterOfLosers.uproject" -WaitMutex

# macOS / Linux
"$UE_ENGINE_DIR/Engine/Build/BatchFiles/Linux/Build.sh" \
  MasterOfLosersEditor Linux Development -Project="$PWD/MasterOfLosers.uproject" -WaitMutex
```

**تنفيذ سكربت Python بدون واجهة (headless):**

```bash
UnrealEditor-Cmd MasterOfLosers.uproject -run=pythonscript -script="Tools/ue_snippets/list_assets.py" -unattended -nosplash
```

**تشغيل اختبارات الأتمتة:**

```bash
UnrealEditor-Cmd MasterOfLosers.uproject -ExecCmds="Automation RunTests Project.Functional;Quit" -unattended -nullrhi -nosplash
```

**تعبئة نسخة قابلة للتشغيل:**

```bash
RunUAT BuildCookRun -project="%CD%\MasterOfLosers.uproject" -noP4 -platform=Win64 \
  -clientconfig=Development -cook -build -stage -pak -archive -archivedirectory="%CD%\Builds"
```

---

## 4. ملاحظات على Git مع Unreal

- ملفات `.uasset` و `.umap` ثنائية ولا يمكن دمجها — استخدم **Git LFS**:
  ```bash
  git lfs install
  ```
  ملف `.gitattributes` في المستودع يعرّف الأنماط المطلوبة مسبقاً.
- ملف `.gitignore` يستثني `Binaries/` و `Intermediate/` و `Saved/` و `DerivedDataCache/`.
- الأصول الثنائية معلّمة `lockable`: استخدم `git lfs lock <path>` قبل تعديل أصل
  يعمل عليه أكثر من شخص، لتجنّب التعارضات غير القابلة للحل.

---

## 5. الحدود

- التحكم بالمحرر يتطلب أن يكون **مفتوحاً** على جهازك؛ لا يمكن فتحه من جلسة سحابية.
- تحرير Blueprints يتم برمجياً عبر `unreal.BlueprintEditorLibrary` وواجهات Python،
  وهو أقل مرونة من تحرير C++ مباشرة — للمنطق المعقّد يُفضّل كتابته في C++
  وكشفه للـ Blueprint عبر `UFUNCTION(BlueprintCallable)`.
- تعديل `.uasset` خارج المحرر غير ممكن؛ كل تغيير على الأصول يمرّ عبر المحرر.
