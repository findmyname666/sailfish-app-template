Name:       harbour-starter
Version:    0.1.0
Release:    1
Summary:    Starter application for Sailfish OS
License:    MIT
Source0:    %{name}-%{version}.tar.bz2
BuildRequires: pkgconfig(sailfishapp)
BuildRequires: pkgconfig(Qt5Quick)
Requires:   sailfishsilica-qt5

%description
A minimal Qt Quick and Sailfish Silica application.

%prep
%setup -q

%build
%qmake5
make %{?_smp_mflags}

%install
%qmake5_install
install -Dm644 LICENSE %{buildroot}%{_datadir}/%{name}/LICENSE

%files
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/*/apps/%{name}.png
