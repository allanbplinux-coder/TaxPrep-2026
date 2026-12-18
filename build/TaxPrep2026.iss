; Inno Setup 6 Script for TaxPrep 2026 (Windows 11)
#ifexist "version_defs.iss"
  #include "version_defs.iss"
#endif
#ifndef MyAppName
  #define MyAppName "TaxPrep Local"
#endif
#ifndef MyAppVersion
  #define MyAppVersion "1.1.1"
#endif
#ifndef MyAppPublisher
  #define MyAppPublisher "Bastidas TaxPrep Local"
#endif
#ifndef MyAppCopyright
  #define MyAppCopyright "© 2026 Bastidas TaxPrep Local. All rights reserved."
#endif
#define MyAppExeName "TaxPrep2026.exe"

[Setup]
AppId={{8D6E4B1A-91C7-4F32-B6E2-20261040TAX1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppCopyright={#MyAppCopyright}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoCopyright={#MyAppCopyright}
VersionInfoProductName={#MyAppName}
VersionInfoDescription=TaxPrep Local Windows 11 Installer
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\installer
OutputBaseFilename=TaxPrep2026_Setup_v{#MyAppVersion}
SetupIconFile=taxprep_2026.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"; LicenseFile: "EULA_bilingual.txt"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"; LicenseFile: "EULA_bilingual.txt"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\TaxPrep2026\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  LicenseAgreeCheck: TNewCheckBox;
  ThemePage: TInputOptionWizardPage;
  AccountPage: TWizardPage;
  SkipAuthCheck: TNewCheckBox;
  UserLbl, PassLbl, ConfirmLbl, AccountNoteLbl: TNewStaticText;
  UserEdit, PassEdit, ConfirmEdit: TNewEdit;
  HasExistingDb: Boolean;

function IsEs: Boolean;
begin
  Result := (ActiveLanguage = 'spanish');
end;

function JsonEscape(const S: string): string;
var
  Res: string;
begin
  Res := S;
  StringChangeEx(Res, '\', '\\', True);
  StringChangeEx(Res, '"', '\"', True);
  StringChangeEx(Res, #13, '', True);
  StringChangeEx(Res, #10, '', True);
  StringChangeEx(Res, #9, ' ', True);
  Result := Res;
end;

procedure UpdateAccountInputsEnabled;
var
  En: Boolean;
begin
  En := (not HasExistingDb) and (not SkipAuthCheck.Checked);
  UserEdit.Enabled := En;
  PassEdit.Enabled := En;
  ConfirmEdit.Enabled := En;
end;

procedure SkipAuthCheckClick(Sender: TObject);
begin
  UpdateAccountInputsEnabled;
end;

procedure LicenseAgreeCheckClick(Sender: TObject);
begin
  WizardForm.LicenseAcceptedRadio.Checked := LicenseAgreeCheck.Checked;
  WizardForm.LicenseNotAcceptedRadio.Checked := not LicenseAgreeCheck.Checked;
  WizardForm.NextButton.Enabled := LicenseAgreeCheck.Checked;
end;

procedure InitializeWizard;
var
  YPos: Integer;
begin
  HasExistingDb := FileExists(ExpandConstant('{localappdata}\TaxPrep2026\taxprep.db'));

  WizardForm.LicenseAcceptedRadio.Visible := False;
  WizardForm.LicenseNotAcceptedRadio.Visible := False;
  WizardForm.LicenseNotAcceptedRadio.Checked := True;
  WizardForm.LicenseAcceptedRadio.Checked := False;

  LicenseAgreeCheck := TNewCheckBox.Create(WizardForm);
  LicenseAgreeCheck.Parent := WizardForm.LicensePage;
  LicenseAgreeCheck.Left := WizardForm.LicenseAcceptedRadio.Left;
  LicenseAgreeCheck.Top := WizardForm.LicenseAcceptedRadio.Top;
  LicenseAgreeCheck.Width := WizardForm.LicenseMemo.Width;
  LicenseAgreeCheck.Height := ScaleY(28);
  LicenseAgreeCheck.Checked := False;
  LicenseAgreeCheck.Font.Style := [fsBold];
  if IsEs then
    LicenseAgreeCheck.Caption := 'He leído, comprendido y acepto los Términos, Condiciones y Exención (ES/EN).'
  else
    LicenseAgreeCheck.Caption := 'I have read, understood, and accept the Terms, Conditions, and Disclaimer (EN/ES).';
  LicenseAgreeCheck.OnClick := @LicenseAgreeCheckClick;

  { Page: Initial Theme (Light / Dark) }
  if IsEs then
    ThemePage := CreateInputOptionPage(
      wpLicense,
      'Apariencia de la Aplicación',
      'Elige el tema visual inicial de TaxPrep Local.',
      'Puedes cambiarlo en cualquier momento dentro del menú de Ajustes (icono de engranaje) en la aplicación:',
      True,
      False
    )
  else
    ThemePage := CreateInputOptionPage(
      wpLicense,
      'Application Appearance',
      'Choose the initial visual theme for TaxPrep Local.',
      'You can switch themes anytime inside the Settings menu (gear icon) inside the app:',
      True,
      False
    );
  if IsEs then
  begin
    ThemePage.Add('Modo Claro (Predeterminado)');
    ThemePage.Add('Modo Oscuro');
  end
  else
  begin
    ThemePage.Add('Light Mode (Default)');
    ThemePage.Add('Dark Mode');
  end;
  ThemePage.SelectedValueIndex := 0;

  { Page: Optional User & Password Protection }
  if IsEs then
    AccountPage := CreateCustomPage(
      ThemePage.ID,
      'Protección por Usuario y Contraseña (Opcional)',
      'Crea un usuario y contraseña para proteger el acceso a los perfiles y SSNs guardados en esta computadora.'
    )
  else
    AccountPage := CreateCustomPage(
      ThemePage.ID,
      'Username & Password Protection (Optional)',
      'Create a local username and password to protect access to saved taxpayer profiles and SSNs on this computer.'
    );

  YPos := ScaleY(4);

  SkipAuthCheck := TNewCheckBox.Create(AccountPage);
  SkipAuthCheck.Parent := AccountPage.Surface;
  SkipAuthCheck.Left := 0;
  SkipAuthCheck.Top := YPos;
  SkipAuthCheck.Width := AccountPage.SurfaceWidth;
  SkipAuthCheck.Height := ScaleY(22);
  SkipAuthCheck.Font.Style := [fsBold];
  if IsEs then
    SkipAuthCheck.Caption := 'Omitir / Saltar este paso (abrir directo sin contraseña)'
  else
    SkipAuthCheck.Caption := 'Skip this step (open app directly without login screen)';
  SkipAuthCheck.Checked := HasExistingDb;
  SkipAuthCheck.Enabled := not HasExistingDb;
  SkipAuthCheck.OnClick := @SkipAuthCheckClick;
  YPos := YPos + ScaleY(30);

  UserLbl := TNewStaticText.Create(AccountPage);
  UserLbl.Parent := AccountPage.Surface;
  UserLbl.Left := 0;
  UserLbl.Top := YPos;
  if IsEs then
    UserLbl.Caption := 'Nombre de Usuario:'
  else
    UserLbl.Caption := 'Username:';
  YPos := YPos + ScaleY(18);

  UserEdit := TNewEdit.Create(AccountPage);
  UserEdit.Parent := AccountPage.Surface;
  UserEdit.Left := 0;
  UserEdit.Top := YPos;
  UserEdit.Width := AccountPage.SurfaceWidth;
  YPos := YPos + ScaleY(30);

  PassLbl := TNewStaticText.Create(AccountPage);
  PassLbl.Parent := AccountPage.Surface;
  PassLbl.Left := 0;
  PassLbl.Top := YPos;
  if IsEs then
    PassLbl.Caption := 'Crear Contraseña (mínimo 4 caracteres):'
  else
    PassLbl.Caption := 'Create Password (minimum 4 characters):';
  YPos := YPos + ScaleY(18);

  PassEdit := TNewEdit.Create(AccountPage);
  PassEdit.Parent := AccountPage.Surface;
  PassEdit.Left := 0;
  PassEdit.Top := YPos;
  PassEdit.Width := AccountPage.SurfaceWidth;
  PassEdit.PasswordChar := '*';
  YPos := YPos + ScaleY(30);

  ConfirmLbl := TNewStaticText.Create(AccountPage);
  ConfirmLbl.Parent := AccountPage.Surface;
  ConfirmLbl.Left := 0;
  ConfirmLbl.Top := YPos;
  if IsEs then
    ConfirmLbl.Caption := 'Confirmar Contraseña (volver a escribir):'
  else
    ConfirmLbl.Caption := 'Confirm Password (re-enter to verify):';
  YPos := YPos + ScaleY(18);

  ConfirmEdit := TNewEdit.Create(AccountPage);
  ConfirmEdit.Parent := AccountPage.Surface;
  ConfirmEdit.Left := 0;
  ConfirmEdit.Top := YPos;
  ConfirmEdit.Width := AccountPage.SurfaceWidth;
  ConfirmEdit.PasswordChar := '*';
  YPos := YPos + ScaleY(32);

  AccountNoteLbl := TNewStaticText.Create(AccountPage);
  AccountNoteLbl.Parent := AccountPage.Surface;
  AccountNoteLbl.Left := 0;
  AccountNoteLbl.Top := YPos;
  AccountNoteLbl.Width := AccountPage.SurfaceWidth;
  AccountNoteLbl.WordWrap := True;
  AccountNoteLbl.AutoSize := False;
  AccountNoteLbl.Height := ScaleY(46);
  if HasExistingDb then
  begin
    if IsEs then
      AccountNoteLbl.Caption := 'Instalación existente detectada: tus perfiles, usuario y contraseña actuales se conservarán automáticamente sin sobrescribirse.'
    else
      AccountNoteLbl.Caption := 'Existing installation detected: your saved profiles, username, and password will be preserved automatically without overwriting.';
  end
  else
  begin
    if IsEs then
      AccountNoteLbl.Caption := 'Nota: Al ser 100% offline sin servidores ni correo, no hay recuperación de contraseña por email. Guarda tus credenciales en un lugar seguro.'
    else
      AccountNoteLbl.Caption := 'Note: Because the app is 100% offline with no servers or email, there is no email password recovery. Keep your credentials in a safe place.';
  end;

  UpdateAccountInputsEnabled;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpLicense then
  begin
    WizardForm.NextButton.Enabled := LicenseAgreeCheck.Checked;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = AccountPage.ID then
  begin
    if (not HasExistingDb) and (not SkipAuthCheck.Checked) then
    begin
      if Trim(UserEdit.Text) = '' then
      begin
        if IsEs then
          MsgBox('Por favor escribe un nombre de usuario o marca la casilla para omitir este paso.', mbError, MB_OK)
        else
          MsgBox('Please enter a username or check the box to skip this step.', mbError, MB_OK);
        Result := False;
        Exit;
      end;
      if Length(PassEdit.Text) < 4 then
      begin
        if IsEs then
          MsgBox('La contraseña debe tener al menos 4 caracteres.', mbError, MB_OK)
        else
          MsgBox('Password must be at least 4 characters long.', mbError, MB_OK);
        Result := False;
        Exit;
      end;
      if PassEdit.Text <> ConfirmEdit.Text then
      begin
        if IsEs then
          MsgBox('Las contraseñas no coinciden. Vuelve a verificar ambos cuadros.', mbError, MB_OK)
        else
          MsgBox('Passwords do not match. Please re-enter both fields.', mbError, MB_OK);
        Result := False;
        Exit;
      end;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  SeedDir, SeedFile, ThemeStr, LangStr, UNameStr, PwdStr, JsonBody: string;
  Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then
  begin
    SeedDir := ExpandConstant('{localappdata}\TaxPrep2026');
    ForceDirectories(SeedDir);
    SeedFile := SeedDir + '\installer_seed.json';

    if ThemePage.SelectedValueIndex = 1 then
      ThemeStr := 'dark'
    else
      ThemeStr := 'light';

    if IsEs then
      LangStr := 'es'
    else
      LangStr := 'en';

    if (not HasExistingDb) and (not SkipAuthCheck.Checked) then
    begin
      UNameStr := Trim(UserEdit.Text);
      PwdStr := PassEdit.Text;
    end
    else
    begin
      UNameStr := '';
      PwdStr := '';
    end;

    JsonBody := '{"theme":"' + ThemeStr + '","language":"' + LangStr +
      '","username":"' + JsonEscape(UNameStr) +
      '","password":"' + JsonEscape(PwdStr) + '"}';
    SetArrayLength(Lines, 1);
    Lines[0] := JsonBody;
    SaveStringsToUTF8File(SeedFile, Lines, False);
  end;
end;
