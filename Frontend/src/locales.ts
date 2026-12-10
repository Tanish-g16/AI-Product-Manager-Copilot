export const supportedLocales = [
  { code: 'en', name: 'English' },
  { code: 'as', name: 'অসমীয়া' },
  { code: 'bn', name: 'বাংলা' },
  { code: 'brx', name: 'बड़ो' },
  { code: 'doi', name: 'डोगरी' },
  { code: 'gu', name: 'ગુજરાતી' },
  { code: 'hi', name: 'हिन्दी' },
  { code: 'kn', name: 'ಕನ್ನಡ' },
  { code: 'ks', name: 'कॉशुर' },
  { code: 'kok', name: 'कोंकणी' },
  { code: 'mai', name: 'मैथिली' },
  { code: 'ml', name: 'മലയാളം' },
  { code: 'mni', name: 'মৈতৈলোন্' },
  { code: 'mr', name: 'मराठी' },
  { code: 'ne', name: 'नेपाली' },
  { code: 'or', name: 'ଓଡ଼ିଆ' },
  { code: 'pa', name: 'ਪੰਜਾਬੀ' },
  { code: 'sa', name: 'संस्कृतम्' },
  { code: 'sat', name: 'ᱥᱟᱱᱛᱟᱲᱤ' },
  { code: 'sd', name: 'سنڌي' },
  { code: 'ta', name: 'தமிழ்' },
  { code: 'te', name: 'తెలుగు' },
  { code: 'ur', name: 'اردو' },
] as const

export type Locale = typeof supportedLocales[number]['code']

export type TranslationKey =
  | 'Understand' | 'Decide' | 'Execute' | 'Workspace' | 'Admin'
  | 'Overview' | 'Feedback' | 'Insights' | 'Feature Requests' | 'Prioritization'
  | 'PRDs & User Stories' | 'AI Copilot' | 'Roadmap' | 'Reports' | 'Settings'
  | 'Product Manager' | 'Import feedback' | 'Search NEXORA' | 'Language'
  | 'New analysis' | 'Analysis history' | 'Ask Nexora'

const translations: Partial<Record<Locale, Partial<Record<TranslationKey, string>>>> = {
  as: { Understand: 'বুজক', Decide: 'সিদ্ধান্ত লওক', Execute: 'কাৰ্যকৰী কৰক', Workspace: 'কৰ্মক্ষেত্ৰ', Admin: 'প্ৰশাসন', Overview: 'সাৰাংশ', Feedback: 'মতামত', Insights: 'অন্তৰ্দৃষ্টি', 'Feature Requests': 'বৈশিষ্ট্যৰ অনুৰোধ', Prioritization: 'অগ্ৰাধিকাৰ', 'AI Copilot': 'AI সহায়ক', Roadmap: 'পথনিৰ্দেশ', Reports: 'প্ৰতিবেদন', Settings: 'ছেটিংছ', 'Product Manager': 'প্ৰডাক্ট মেনেজাৰ', 'Import feedback': 'মতামত আমদানি কৰক', Language: 'ভাষা', 'New analysis': 'নতুন বিশ্লেষণ', 'Analysis history': 'বিশ্লেষণৰ ইতিহাস', 'Ask Nexora': 'Nexora-ক সুধক' },
  bn: { Understand: 'বুঝুন', Decide: 'সিদ্ধান্ত নিন', Execute: 'কার্যকর করুন', Workspace: 'কর্মক্ষেত্র', Admin: 'প্রশাসন', Overview: 'সারসংক্ষেপ', Feedback: 'মতামত', Insights: 'অন্তর্দৃষ্টি', 'Feature Requests': 'ফিচারের অনুরোধ', Prioritization: 'অগ্রাধিকার', 'AI Copilot': 'AI সহকারী', Roadmap: 'রোডম্যাপ', Reports: 'রিপোর্ট', Settings: 'সেটিংস', 'Product Manager': 'প্রোডাক্ট ম্যানেজার', 'Import feedback': 'মতামত আমদানি করুন', Language: 'ভাষা', 'New analysis': 'নতুন বিশ্লেষণ', 'Analysis history': 'বিশ্লেষণের ইতিহাস', 'Ask Nexora': 'Nexora-কে জিজ্ঞাসা করুন' },
  brx: { Understand: 'बुजिनो', Decide: 'साफाय', Execute: 'मावफुं', Workspace: 'थाखो', Admin: 'सासन', Overview: 'सारांस', Feedback: 'फिननाय', Insights: 'बुजिनाय', 'Feature Requests': 'गुन माबोरनाय', Prioritization: 'सिगांथि', 'AI Copilot': 'AI मददगार', Roadmap: 'लामाफारि', Reports: 'रिपर्ट', Settings: 'सेटिं', 'Product Manager': 'प्रडक्ट मेनेजार', 'Import feedback': 'फिननाय लाबो', Language: 'राव', 'New analysis': 'गोदान नायबिजिरनाय', 'Analysis history': 'नायबिजिरनाय जिरायथि', 'Ask Nexora': 'Nexora सों' },
  doi: { Understand: 'समझो', Decide: 'फैसला करो', Execute: 'अमल करो', Workspace: 'कार्यक्षेत्र', Admin: 'प्रशासन', Overview: 'सार', Feedback: 'प्रतिक्रिया', Insights: 'अंतर्दृष्टि', 'Feature Requests': 'सुविधा अनुरोध', Prioritization: 'प्राथमिकता', 'AI Copilot': 'AI सहायक', Roadmap: 'मार्गयोजना', Reports: 'रिपोर्ट', Settings: 'सेटिंग्स', 'Product Manager': 'उत्पाद प्रबंधक', 'Import feedback': 'प्रतिक्रिया आयात करो', Language: 'भाशा', 'New analysis': 'नमां विश्लेषण', 'Analysis history': 'विश्लेषण इतिहास', 'Ask Nexora': 'Nexora कन्नै पुच्छो' },
  gu: { Understand: 'સમજો', Decide: 'નિર્ણય લો', Execute: 'અમલ કરો', Workspace: 'કાર્યસ્થળ', Admin: 'વ્યવસ્થાપક', Overview: 'ઝાંખી', Feedback: 'પ્રતિસાદ', Insights: 'અંતર્દૃષ્ટિ', 'Feature Requests': 'સુવિધા વિનંતીઓ', Prioritization: 'પ્રાથમિકતા', 'AI Copilot': 'AI સહાયક', Roadmap: 'રોડમેપ', Reports: 'અહેવાલો', Settings: 'સેટિંગ્સ', 'Product Manager': 'પ્રોડક્ટ મેનેજર', 'Import feedback': 'પ્રતિસાદ આયાત કરો', Language: 'ભાષા', 'New analysis': 'નવું વિશ્લેષણ', 'Analysis history': 'વિશ્લેષણ ઇતિહાસ', 'Ask Nexora': 'Nexora ને પૂછો' },
  hi: { Understand: 'समझें', Decide: 'निर्णय लें', Execute: 'कार्यान्वित करें', Workspace: 'कार्यक्षेत्र', Admin: 'प्रशासन', Overview: 'अवलोकन', Feedback: 'प्रतिक्रिया', Insights: 'अंतर्दृष्टि', 'Feature Requests': 'फ़ीचर अनुरोध', Prioritization: 'प्राथमिकता', 'PRDs & User Stories': 'PRD और यूज़र स्टोरी', 'AI Copilot': 'AI सहायक', Roadmap: 'रोडमैप', Reports: 'रिपोर्ट', Settings: 'सेटिंग', 'Product Manager': 'प्रोडक्ट मैनेजर', 'Import feedback': 'प्रतिक्रिया आयात करें', 'Search NEXORA': 'NEXORA खोजें', Language: 'भाषा', 'New analysis': 'नया विश्लेषण', 'Analysis history': 'विश्लेषण इतिहास', 'Ask Nexora': 'Nexora से पूछें' },
  kn: { Understand: 'ಅರ್ಥಮಾಡಿಕೊಳ್ಳಿ', Decide: 'ನಿರ್ಧರಿಸಿ', Execute: 'ಕಾರ್ಯಗತಗೊಳಿಸಿ', Workspace: 'ಕಾರ್ಯಕ್ಷೇತ್ರ', Admin: 'ನಿರ್ವಹಣೆ', Overview: 'ಅವಲೋಕನ', Feedback: 'ಪ್ರತಿಕ್ರಿಯೆ', Insights: 'ಒಳನೋಟಗಳು', 'Feature Requests': 'ವೈಶಿಷ್ಟ್ಯ ವಿನಂತಿಗಳು', Prioritization: 'ಆದ್ಯತೆ', 'AI Copilot': 'AI ಸಹಾಯಕ', Roadmap: 'ರೋಡ್‌ಮ್ಯಾಪ್', Reports: 'ವರದಿಗಳು', Settings: 'ಸೆಟ್ಟಿಂಗ್‌ಗಳು', 'Product Manager': 'ಉತ್ಪನ್ನ ನಿರ್ವಾಹಕ', 'Import feedback': 'ಪ್ರತಿಕ್ರಿಯೆ ಆಮದು ಮಾಡಿ', Language: 'ಭಾಷೆ', 'New analysis': 'ಹೊಸ ವಿಶ್ಲೇಷಣೆ', 'Analysis history': 'ವಿಶ್ಲೇಷಣೆ ಇತಿಹಾಸ', 'Ask Nexora': 'Nexora ಅನ್ನು ಕೇಳಿ' },
  ks: { Understand: 'سمجیو', Decide: 'فیصلہ کریو', Execute: 'عمل کریو', Workspace: 'جایِ کار', Admin: 'انتظامیہ', Overview: 'جائزہ', Feedback: 'رائے', Insights: 'بصیرت', 'Feature Requests': 'خصوصیت درخواست', Prioritization: 'ترجیح', 'AI Copilot': 'AI مددگار', Roadmap: 'راہنامہ', Reports: 'رپورٹ', Settings: 'ترتیب', 'Product Manager': 'پروڈکٹ منیجر', 'Import feedback': 'رائے درآمد کریو', Language: 'زبان', 'New analysis': 'نٔو تجزیہ', 'Analysis history': 'تجزیہ ریکارڈ', 'Ask Nexora': 'Nexora سۭتۍ پٔژھیو' },
  kok: { Understand: 'समजून घेवचें', Decide: 'निर्णय घेवचो', Execute: 'अंमल करचो', Workspace: 'कार्य जागो', Admin: 'प्रशासन', Overview: 'आढावो', Feedback: 'अभिप्राय', Insights: 'अंतर्दृष्टी', 'Feature Requests': 'वैशिष्ट्य विनंती', Prioritization: 'प्राधान्य', 'AI Copilot': 'AI सहाय्यक', Roadmap: 'मार्गयोजना', Reports: 'अहवाल', Settings: 'मांडावळ', 'Product Manager': 'उत्पादन व्यवस्थापक', 'Import feedback': 'अभिप्राय आयात करचो', Language: 'भास', 'New analysis': 'नवो विश्लेषण', 'Analysis history': 'विश्लेषण इतिहास', 'Ask Nexora': 'Nexora क विचारात' },
  mai: { Understand: 'बुझू', Decide: 'निर्णय लिअ', Execute: 'कार्यान्वयन करू', Workspace: 'कार्यस्थल', Admin: 'प्रशासन', Overview: 'अवलोकन', Feedback: 'प्रतिक्रिया', Insights: 'अंतर्दृष्टि', 'Feature Requests': 'सुविधा अनुरोध', Prioritization: 'प्राथमिकता', 'AI Copilot': 'AI सहायक', Roadmap: 'मार्गयोजना', Reports: 'रिपोर्ट', Settings: 'सेटिंग', 'Product Manager': 'उत्पाद प्रबंधक', 'Import feedback': 'प्रतिक्रिया आयात करू', Language: 'भाषा', 'New analysis': 'नव विश्लेषण', 'Analysis history': 'विश्लेषण इतिहास', 'Ask Nexora': 'Nexora सँ पूछू' },
  ml: { Understand: 'മനസ്സിലാക്കുക', Decide: 'തീരുമാനിക്കുക', Execute: 'നടപ്പിലാക്കുക', Workspace: 'പ്രവർത്തനമേഖല', Admin: 'ഭരണനിർവഹണം', Overview: 'അവലോകനം', Feedback: 'അഭിപ്രായം', Insights: 'ഉൾക്കാഴ്ചകൾ', 'Feature Requests': 'സവിശേഷതാ അഭ്യർത്ഥനകൾ', Prioritization: 'മുൻഗണന', 'AI Copilot': 'AI സഹായി', Roadmap: 'റോഡ്‌മാപ്പ്', Reports: 'റിപ്പോർട്ടുകൾ', Settings: 'ക്രമീകരണങ്ങൾ', 'Product Manager': 'ഉൽപ്പന്ന മാനേജർ', 'Import feedback': 'അഭിപ്രായം ഇറക്കുമതി ചെയ്യുക', Language: 'ഭാഷ', 'New analysis': 'പുതിയ വിശകലനം', 'Analysis history': 'വിശകലന ചരിത്രം', 'Ask Nexora': 'Nexora-യോട് ചോദിക്കുക' },
  mni: { Understand: 'খঙদোকউ', Decide: 'লৌথোকউ', Execute: 'শেমদোকউ', Workspace: 'থবক মফম', Admin: 'শাসন', Overview: 'মপান থোকপা', Feedback: 'পাউজেল', Insights: 'মরুওইবা ৱাহং', 'Feature Requests': 'ফিচর পাউজেল', Prioritization: 'অহানবা থবক', 'AI Copilot': 'AI মতমগী মীৎ', Roadmap: 'লম্বী', Reports: 'রিপোর্ট', Settings: 'সেটিংশিং', 'Product Manager': 'প্রডাক্ট মেনেজর', 'Import feedback': 'পাউজেল লাকউ', Language: 'লোল', 'New analysis': 'অনৌবা অমাং-অশাং', 'Analysis history': 'অমাং-অশাংগী ইতিহাস', 'Ask Nexora': 'Nexora হংদোকউ' },
  mr: { Understand: 'समजून घ्या', Decide: 'निर्णय घ्या', Execute: 'अंमलात आणा', Workspace: 'कार्यक्षेत्र', Admin: 'प्रशासन', Overview: 'आढावा', Feedback: 'अभिप्राय', Insights: 'अंतर्दृष्टी', 'Feature Requests': 'वैशिष्ट्य विनंत्या', Prioritization: 'प्राधान्यक्रम', 'AI Copilot': 'AI सहाय्यक', Roadmap: 'रोडमॅप', Reports: 'अहवाल', Settings: 'सेटिंग्ज', 'Product Manager': 'उत्पादन व्यवस्थापक', 'Import feedback': 'अभिप्राय आयात करा', Language: 'भाषा', 'New analysis': 'नवीन विश्लेषण', 'Analysis history': 'विश्लेषण इतिहास', 'Ask Nexora': 'Nexora ला विचारा' },
  ne: { Understand: 'बुझ्नुहोस्', Decide: 'निर्णय गर्नुहोस्', Execute: 'कार्यान्वयन गर्नुहोस्', Workspace: 'कार्यस्थल', Admin: 'प्रशासन', Overview: 'अवलोकन', Feedback: 'प्रतिक्रिया', Insights: 'अन्तर्दृष्टि', 'Feature Requests': 'सुविधा अनुरोध', Prioritization: 'प्राथमिकता', 'AI Copilot': 'AI सहायक', Roadmap: 'रोडम्याप', Reports: 'प्रतिवेदन', Settings: 'सेटिङ', 'Product Manager': 'उत्पादन प्रबन्धक', 'Import feedback': 'प्रतिक्रिया आयात गर्नुहोस्', Language: 'भाषा', 'New analysis': 'नयाँ विश्लेषण', 'Analysis history': 'विश्लेषण इतिहास', 'Ask Nexora': 'Nexora लाई सोध्नुहोस्' },
  or: { Understand: 'ବୁଝନ୍ତୁ', Decide: 'ନିଷ୍ପତ୍ତି ନିଅନ୍ତୁ', Execute: 'କାର୍ଯ୍ୟକାରୀ କରନ୍ତୁ', Workspace: 'କାର୍ଯ୍ୟକ୍ଷେତ୍ର', Admin: 'ପ୍ରଶାସନ', Overview: 'ସମୀକ୍ଷା', Feedback: 'ମତାମତ', Insights: 'ଅନ୍ତର୍ଦୃଷ୍ଟି', 'Feature Requests': 'ବୈଶିଷ୍ଟ୍ୟ ଅନୁରୋଧ', Prioritization: 'ପ୍ରାଥମିକତା', 'AI Copilot': 'AI ସହାୟକ', Roadmap: 'ରୋଡମ୍ୟାପ', Reports: 'ରିପୋର୍ଟ', Settings: 'ସେଟିଂ', 'Product Manager': 'ପ୍ରଡକ୍ଟ ମ୍ୟାନେଜର', 'Import feedback': 'ମତାମତ ଆମଦାନି କରନ୍ତୁ', Language: 'ଭାଷା', 'New analysis': 'ନୂତନ ବିଶ୍ଳେଷଣ', 'Analysis history': 'ବିଶ୍ଳେଷଣ ଇତିହାସ', 'Ask Nexora': 'Nexora କୁ ପଚାରନ୍ତୁ' },
  pa: { Understand: 'ਸਮਝੋ', Decide: 'ਫੈਸਲਾ ਕਰੋ', Execute: 'ਲਾਗੂ ਕਰੋ', Workspace: 'ਕਾਰਜ-ਖੇਤਰ', Admin: 'ਪ੍ਰਸ਼ਾਸਨ', Overview: 'ਸੰਖੇਪ', Feedback: 'ਫੀਡਬੈਕ', Insights: 'ਸੂਝ', 'Feature Requests': 'ਵਿਸ਼ੇਸ਼ਤਾ ਬੇਨਤੀਆਂ', Prioritization: 'ਤਰਜੀਹ', 'AI Copilot': 'AI ਸਹਾਇਕ', Roadmap: 'ਰੋਡਮੈਪ', Reports: 'ਰਿਪੋਰਟਾਂ', Settings: 'ਸੈਟਿੰਗਾਂ', 'Product Manager': 'ਉਤਪਾਦ ਪ੍ਰਬੰਧਕ', 'Import feedback': 'ਫੀਡਬੈਕ ਆਯਾਤ ਕਰੋ', Language: 'ਭਾਸ਼ਾ', 'New analysis': 'ਨਵਾਂ ਵਿਸ਼ਲੇਸ਼ਣ', 'Analysis history': 'ਵਿਸ਼ਲੇਸ਼ਣ ਇਤਿਹਾਸ', 'Ask Nexora': 'Nexora ਨੂੰ ਪੁੱਛੋ' },
  sa: { Understand: 'अवगच्छतु', Decide: 'निर्णयं करोतु', Execute: 'कार्यान्वयतु', Workspace: 'कार्यस्थलम्', Admin: 'प्रशासनम्', Overview: 'अवलोकनम्', Feedback: 'प्रतिक्रिया', Insights: 'अन्तर्दृष्टिः', 'Feature Requests': 'विशेषतायाचनाः', Prioritization: 'प्राथमिकता', 'AI Copilot': 'AI सहायकः', Roadmap: 'मार्गयोजना', Reports: 'प्रतिवेदनानि', Settings: 'विन्यासाः', 'Product Manager': 'उत्पादप्रबन्धकः', 'Import feedback': 'प्रतिक्रियां आयातयतु', Language: 'भाषा', 'New analysis': 'नूतनं विश्लेषणम्', 'Analysis history': 'विश्लेषणेतिहासः', 'Ask Nexora': 'Nexora पृच्छतु' },
  sat: { Understand: 'ᱵᱩᱡᱷᱢᱮ', Decide: 'ᱵᱤᱱᱤᱰ ᱢᱮ', Execute: 'ᱠᱟᱹᱢᱤ ᱢᱮ', Workspace: 'ᱠᱟᱹᱢᱤ ᱡᱟᱭᱜᱟ', Admin: 'ᱥᱟᱥᱚᱱ', Overview: 'ᱥᱟᱨᱟᱝᱥ', Feedback: 'ᱨᱟᱹᱭ', Insights: 'ᱵᱩᱡᱷᱟᱹᱣ', 'Feature Requests': 'ᱜᱩᱱ ᱟᱨᱡᱤ', Prioritization: 'ᱟᱹᱰᱤ ᱢᱟᱹᱱ', 'AI Copilot': 'AI ᱜᱚᱲᱚᱣᱟᱱ', Roadmap: 'ᱦᱚᱨ ᱱᱟᱠᱥᱟ', Reports: 'ᱨᱤᱯᱚᱨᱴ', Settings: 'ᱥᱮᱴᱤᱝ', 'Product Manager': 'ᱯᱨᱚᱰᱚᱠᱴ ᱢᱮᱱᱮᱡᱟᱨ', 'Import feedback': 'ᱨᱟᱹᱭ ᱟᱹᱜᱩᱢᱮ', Language: 'ᱯᱟᱹᱨᱥᱤ', 'New analysis': 'ᱱᱟᱶᱟ ᱵᱤᱥᱞᱮᱥᱚᱱ', 'Analysis history': 'ᱵᱤᱥᱞᱮᱥᱚᱱ ᱦᱤᱥᱟᱹᱵ', 'Ask Nexora': 'Nexora ᱠᱩᱞᱤᱢᱮ' },
  sd: { Understand: 'سمجھو', Decide: 'فيصلو ڪريو', Execute: 'عمل ڪريو', Workspace: 'ڪم جي جڳهه', Admin: 'انتظاميا', Overview: 'جائزو', Feedback: 'راءِ', Insights: 'بصيرت', 'Feature Requests': 'خاصيت جون درخواستون', Prioritization: 'ترجيح', 'AI Copilot': 'AI مددگار', Roadmap: 'روڊميپ', Reports: 'رپورٽون', Settings: 'سيٽنگون', 'Product Manager': 'پراڊڪٽ مئنيجر', 'Import feedback': 'راءِ درآمد ڪريو', Language: 'ٻولي', 'New analysis': 'نئون تجزيو', 'Analysis history': 'تجزيي جي تاريخ', 'Ask Nexora': 'Nexora کان پڇو' },
  ta: { Understand: 'புரிந்துகொள்ளுங்கள்', Decide: 'முடிவு செய்யுங்கள்', Execute: 'செயல்படுத்துங்கள்', Workspace: 'பணியிடம்', Admin: 'நிர்வாகம்', Overview: 'கண்ணோட்டம்', Feedback: 'கருத்து', Insights: 'நுண்ணறிவுகள்', 'Feature Requests': 'அம்சக் கோரிக்கைகள்', Prioritization: 'முன்னுரிமை', 'AI Copilot': 'AI உதவியாளர்', Roadmap: 'திட்டப்பாதை', Reports: 'அறிக்கைகள்', Settings: 'அமைப்புகள்', 'Product Manager': 'தயாரிப்பு மேலாளர்', 'Import feedback': 'கருத்தை இறக்குமதி செய்', Language: 'மொழி', 'New analysis': 'புதிய பகுப்பாய்வு', 'Analysis history': 'பகுப்பாய்வு வரலாறு', 'Ask Nexora': 'Nexora-விடம் கேளுங்கள்' },
  te: { Understand: 'అర్థం చేసుకోండి', Decide: 'నిర్ణయించండి', Execute: 'అమలు చేయండి', Workspace: 'కార్యస్థలం', Admin: 'నిర్వహణ', Overview: 'అవలోకనం', Feedback: 'అభిప్రాయం', Insights: 'అంతర్దృష్టులు', 'Feature Requests': 'ఫీచర్ అభ్యర్థనలు', Prioritization: 'ప్రాధాన్యత', 'AI Copilot': 'AI సహాయకుడు', Roadmap: 'రోడ్‌మ్యాప్', Reports: 'నివేదికలు', Settings: 'సెట్టింగ్‌లు', 'Product Manager': 'ప్రొడక్ట్ మేనేజర్', 'Import feedback': 'అభిప్రాయాన్ని దిగుమతి చేయండి', Language: 'భాష', 'New analysis': 'కొత్త విశ్లేషణ', 'Analysis history': 'విశ్లేషణ చరిత్ర', 'Ask Nexora': 'Nexoraని అడగండి' },
  ur: { Understand: 'سمجھیں', Decide: 'فیصلہ کریں', Execute: 'عمل کریں', Workspace: 'کام کی جگہ', Admin: 'انتظامیہ', Overview: 'جائزہ', Feedback: 'رائے', Insights: 'بصیرت', 'Feature Requests': 'خصوصیت کی درخواستیں', Prioritization: 'ترجیح', 'AI Copilot': 'AI معاون', Roadmap: 'روڈمیپ', Reports: 'رپورٹس', Settings: 'ترتیبات', 'Product Manager': 'پروڈکٹ مینیجر', 'Import feedback': 'رائے درآمد کریں', Language: 'زبان', 'New analysis': 'نیا تجزیہ', 'Analysis history': 'تجزیے کی تاریخ', 'Ask Nexora': 'Nexora سے پوچھیں' },
}

export function isLocale(value: string): value is Locale {
  return supportedLocales.some(locale => locale.code === value)
}

export function translate(locale: Locale, key: TranslationKey): string {
  return translations[locale]?.[key] ?? key
}

export function localeLanguageName(locale: Locale): string {
  return supportedLocales.find(item => item.code === locale)?.name ?? 'English'
}
